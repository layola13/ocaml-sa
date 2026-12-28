#!/usr/bin/env python3
"""Audit: the five .cmi knobs are documented in the README.

bin/main.ml reads five .cmi-related switches that README never
mentioned: OCAML_SA_CMI_CACHE (forkserver preload of hot
dependency .cmi files, off by default because it measured as a
loss at every threshold tried), OCAML_SA_CMI_HOT (the hot
threshold, default 8, a bad value silently falls back to 8),
OCAML_SA_CMI_SCOPE (name the .cmi directory explicitly and keep
it; two builds pointed at one directory get the old sharing
back), OCAML_SA_CMI_TRACE (append each worker's actually loaded
persistent units to a path; empty is off), and
OCAML_SA_NO_CMI_STAT (force the full hash every time instead of
trusting the stat stamp). A reader bisecting a .cmi problem or
chasing compile time had no way to find any of them, and no
warning that CMI_HOT is the one numeric knob that does not fail
loudly on a typo.

Pinned, 2026-12-28:
- CMI_CACHE and NO_CMI_STAT go through env_on (unset, empty or
  "0" is off); the cache preload is skipped entirely when off,
  and NO_CMI_STAT flips cmi_stat_on so the stamp is not trusted;
- CMI_HOT defaults to 8 both unset and unparseable, and hot
  means at least that many dependents;
- CMI_SCOPE with a non-empty value mkdirs tolerating EEXIST and
  is not owned (kept on exit); unset or empty gets a private
  per-pid temp directory that is owned and cleaned up;
- CMI_TRACE is off unset or empty, otherwise appends;
- README's usage block names all five with those semantics,
  including the measured-loss reason the cache is opt-in and
  the silent CMI_HOT fallback;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/cmi_knob_claim_audit.py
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
ci = read(".github/workflows/ci.yml")

# --- source semantics -------------------------------------------------------
check("env_on spelling: unset, empty or 0 is off",
      'let env_on name =\n    match Sys.getenv_opt name with '
      'Some ("" | "0") | None -> false | Some _ -> true' in main_ml)
check("CMI_CACHE gates the preload through env_on",
      'if not (env_on "OCAML_SA_CMI_CACHE") then 0' in main_ml
      and "preload_project ~includes:user_includes" in main_ml)
check("CMI_CACHE comment: off unless asked, measured loss",
      "The sharing is off unless OCAML_SA_CMI_CACHE=1" in main_ml
      and "measured as a" in main_ml and "docs/CMI-REPRO.md" in main_ml)
check("CMI_HOT default 8 unset and unparseable",
      'match Sys.getenv_opt "OCAML_SA_CMI_HOT" with\n'
      '          | Some v -> Option.value (int_of_string_opt v) '
      '~default:8\n          | None -> 8' in main_ml)
check("hot means at least threshold dependents",
      ">= hot_threshold" in main_ml)
check("CMI_SCOPE explicit dir kept, EEXIST tolerated, not owned",
      'match Sys.getenv_opt "OCAML_SA_CMI_SCOPE" with\n'
      '        | Some d when d <> "" ->' in main_ml
      and "Unix.EEXIST" in main_ml and "(d, false)" in main_ml)
check("CMI_SCOPE default is a private owned per-pid temp dir",
      '"ocaml_sa_%d_%d" build_pid n' in main_ml
      and "(attempt 0, true)" in main_ml
      and "if owned then" in main_ml)
check("CMI_SCOPE comment: explicit keeps it, sharing warning",
      "OCAML_SA_CMI_SCOPE names the directory explicitly and keeps it"
      in main_ml
      and "two builds pointed" in main_ml)
check("CMI_TRACE off unset or empty, appends otherwise",
      'match Sys.getenv_opt "OCAML_SA_CMI_TRACE" with\n'
      '  | None | Some "" -> ()' in main_ml
      and "Open_append" in main_ml
      and "Env.used_persistent ()" in main_ml)
check("NO_CMI_STAT flips cmi_stat_on through env_on",
      'let cmi_stat_on = not (env_on "OCAML_SA_NO_CMI_STAT") in'
      in main_ml)
check("stat stamp is size, mtime, inode, device",
      '"%d:%Ld:%d:%d" st.Unix.st_size' in main_ml
      and "st.Unix.st_ino" in main_ml and "st.Unix.st_dev" in main_ml)
check("NO_CMI_STAT comment: forces the hash every time",
      "OCAML_SA_NO_CMI_STAT=1 forces the hash every time" in main_ml)

# --- README claims ----------------------------------------------------------
for knob in ("OCAML_SA_CMI_CACHE", "OCAML_SA_CMI_HOT",
             "OCAML_SA_CMI_SCOPE", "OCAML_SA_CMI_TRACE",
             "OCAML_SA_NO_CMI_STAT"):
    check("README names %s" % knob, knob in flat)
for phrase in ("cmi 调试/二分开关",
               "默认关",
               "实测负收益",
               "热阈值默认 8",
               "写错静默回落 8",
               "显式指定 .cmi 目录且保留",
               "两构建同指一目录恢复旧共享",
               "追加每 worker 实际载入",
               "空为关",
               "强制每次全哈希",
               "不信 stat stamp"):
    check("README claims: %s" % phrase, phrase in flat)

check("README scripts index lists this audit",
      "scripts/cmi_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/cmi_knob_claim_audit.py" in ci)

print("%d/%d checks green" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
