#!/usr/bin/env python3
"""Audit: the eight diagnostic/profiling knobs are in the README.

The frontend reads eight diagnostic switches README never
mentioned: OCAML_SA_PROFILE (SIGPROF sampling inside a unit
worker, each sample carrying its section, forty frames, appended
to the path on the way out), OCAML_SA_PROFILE_MS (the sampling
interval in milliseconds, default 4, a bad value silently falls
back to 4), OCAML_SA_DCE_PROFILE (the same sampling inside a DCE
summary worker, fixed 2ms, twelve frames), OCAML_SA_DCE_TIMING
(per-phase DCE timing to stderr), OCAML_SA_DCE_SUBTIMING
(sub-phase accounting inside a summary worker),
OCAML_SA_DCE_STATS (the --dce-stats flag's environment spelling,
elimination statistics to stderr), OCAML_SA_BACKWARD_DEBUG (per
function, why br+label interval copies were rejected), and
OCAML_SA_SPAWN_CENSUS (one appended record per fork call site;
units served from the unit cache are not counted, so a census
run is a cold run). Anyone chasing compile time past
OCAML_SA_TIMING's stage lumps had no way to find any of them,
and no warning that PROFILE_MS does not fail loudly on a typo
or that a warm census silently undercounts.

Pinned, 2026-12-28:
- PROFILE and DCE_PROFILE and SPAWN_CENSUS are paths: unset or
  empty is off, anything else appends (never truncates);
- PROFILE samples carry the section and forty frames,
  DCE_PROFILE is fixed 2ms and twelve frames, both SIGPROF;
- PROFILE_MS defaults to 4ms unset and unparseable;
- DCE_TIMING, DCE_SUBTIMING and BACKWARD_DEBUG go through
  env_flag (unset, empty or "0" is off) and print to stderr;
- DCE_STATS goes through env_on and is the same switch as
  --dce-stats;
- SPAWN_CENSUS records go out in one O_APPEND write per unit
  and cached units are not counted;
- README's usage block names all eight with those semantics,
  including the silent PROFILE_MS fallback and the cold-run
  census warning;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/diagnostic_knob_claim_audit.py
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
spawn_ml = read("bin/spawn_plan.ml")
ci = read(".github/workflows/ci.yml")

# --- source semantics -------------------------------------------------------
check("PROFILE is a path, off unset or empty, appends on exit",
      'match Sys.getenv_opt "OCAML_SA_PROFILE" with\n'
      '  | None | Some "" -> ()' in main_ml
      and "open_out_gen [ Open_append; Open_creat ] 0o644 path"
      in main_ml)
check("PROFILE samples carry section and forty frames, SIGPROF",
      "Sys.set_signal Sys.sigprof" in main_ml
      and "(!type_section, Printexc.get_callstack 40)" in main_ml
      and 'Printf.fprintf oc "=== %s\\n" section' in main_ml)
check("PROFILE_MS default 4ms unset and unparseable",
      'match Sys.getenv_opt "OCAML_SA_PROFILE_MS" with\n'
      '        | Some v -> (try float_of_string v /. 1000. '
      'with _ -> 0.004)\n'
      '        | None -> 0.004' in main_ml)
check("DCE_PROFILE is a path, off unset or empty, appends",
      'match Sys.getenv_opt "OCAML_SA_DCE_PROFILE" with\n'
      '  | None | Some "" -> ()' in dce_ml
      and "open_out_gen [ Open_append; Open_creat ] 0o644 path"
      in dce_ml)
check("DCE_PROFILE fixed 2ms, twelve frames, SIGPROF",
      "Printexc.get_callstack 12" in dce_ml
      and "{ Unix.it_interval = 0.002; Unix.it_value = 0.002 }"
      in dce_ml
      and "Sys.set_signal Sys.sigprof" in dce_ml)
check("dce env_flag spelling: unset, empty or 0 is off",
      'let env_flag name =\n'
      '  match Sys.getenv_opt name with Some ("" | "0") | None '
      '-> false | Some _ -> true' in dce_ml)
check("DCE_TIMING through env_flag, phase lines to stderr",
      'let dce_timing = env_flag "OCAML_SA_DCE_TIMING"' in dce_ml
      and '"ocaml-sa: dce-phase:' in dce_ml
      and '"ocaml-sa: dce worker:' in dce_ml)
check("DCE_SUBTIMING through env_flag, sub lines to stderr",
      'let dce_subtiming = env_flag "OCAML_SA_DCE_SUBTIMING"'
      in dce_ml
      and '"ocaml-sa: dce sub:' in dce_ml
      and "dce_sub_report ();" in dce_ml)
check("DCE_STATS through env_on, same switch as --dce-stats",
      'let dce_stats = ref (env_on "OCAML_SA_DCE_STATS") in'
      in main_ml
      and '| "--dce-stats" :: rest -> dce_stats := true; parse rest'
      in main_ml
      and "Dce.stats_to_string st" in main_ml)
check("BACKWARD_DEBUG through env_flag, rejection counts out",
      'let backward_debug = env_flag "OCAML_SA_BACKWARD_DEBUG"'
      in main_ml
      and '"backward-debug " ^ String.concat " " parts' in main_ml
      and "Diagnostic only; off by default" in main_ml)
check("SPAWN_CENSUS is a path, off unset or empty, O_APPEND",
      'match Sys.getenv_opt "OCAML_SA_SPAWN_CENSUS" with\n'
      '  | None | Some "" -> ()' in spawn_ml
      and "Unix.O_APPEND" in spawn_ml)
check("SPAWN_CENSUS comment: cached units not counted, cold run",
      "Units served from the unit cache are not type-checked"
      in spawn_ml
      and "a census run is a cold run" in spawn_ml)
check("spawn transform itself stays disabled",
      "let transform_enabled = false" in spawn_ml)

# --- README claims ----------------------------------------------------------
for knob in ("OCAML_SA_PROFILE", "OCAML_SA_PROFILE_MS",
             "OCAML_SA_DCE_PROFILE", "OCAML_SA_DCE_TIMING",
             "OCAML_SA_DCE_SUBTIMING", "OCAML_SA_DCE_STATS",
             "OCAML_SA_BACKWARD_DEBUG", "OCAML_SA_SPAWN_CENSUS"):
    check("README names %s" % knob, knob in flat)
for phrase in ("诊断/剖析开关",
               "SIGPROF 采样",
               "每样本带 section",
               "40 帧",
               "退出时追加",
               "采样间隔毫秒默认 4",
               "写错静默回落 4ms",
               "固定 2ms、12 帧",
               "DCE 分相计时",
               "summary worker 子相账",
               "等同 --dce-stats",
               "消除统计",
               "br+label 拷贝被拒原因",
               "每 fork 调用点一条记录",
               "缓存命中单元不计",
               "须冷跑",
               "路径类空为关、只追加不截断"):
    check("README claims: %s" % phrase, phrase in flat)

check("README scripts index lists this audit",
      "scripts/diagnostic_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/diagnostic_knob_claim_audit.py" in ci)

print("%d/%d checks green" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
