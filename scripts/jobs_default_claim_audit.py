#!/usr/bin/env python3
"""Audit: OCAML_SA_JOBS default is stated precisely in README.

README's usage block said the parallelism defaults to 4. That
is only the frontend: bin/main.ml takes 4 when the variable is
unset or 0, but split_units.py and project_cmi.py take
min(4, cpu_count) in the same case, so on a small machine the
splitter and the cmi stage run fewer jobs than README promised.
The =0-is-auto spelling and the loud failure on a misspelled
value were also undocumented where users look.

Pinned, 2026-12-28:
- frontend: unset or 0 -> 4, positive int -> itself, anything
  else loud exit 2;
- split_units.py / project_cmi.py: unset or 0 -> None ->
  min(4, cpu_count or 1);
- README usage block states all three defaults, the =0 auto
  spelling, and the loud failure;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/jobs_default_claim_audit.py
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

check("frontend unset or 0 -> 4 jobs",
      '| None | Some "0" -> 4' in main_ml)
check("frontend misspelled JOBS is loud exit 2",
      "OCAML_SA_JOBS is not a job count" in main_ml)

for rel in ("scripts/split_units.py", "scripts/project_cmi.py"):
    src = read(rel)
    # The splitter reads the knob through env_count so a
    # misspelling dies naming the knob at exit 2, like the
    # frontend; project_cmi still spells the bare int().
    spelling = ('default=env_count("OCAML_SA_JOBS",'
                if rel.endswith("split_units.py") else
                'default=int(os.environ.get("OCAML_SA_JOBS", "0")) or None')
    check(rel + " unset or 0 -> None", spelling in src)
    check(rel + " auto -> min(4, cpu_count)",
          "jobs = a.jobs or min(4, os.cpu_count() or 1)" in src)

start = flat.find("用法速查")
end = flat.find("wasm 档", start)
usage_block = flat[start:end] if start != -1 and end != -1 else ""
check("README usage block found", bool(usage_block))
check("README no longer claims a flat default of 4",
      "OCAML_SA_JOBS（并行度， 默认 4）" not in usage_block)
check("README states frontend default 4",
      "前端默认 4" in usage_block)
check("README states splitter/cmi min(4, cpu) default",
      "min(4, 核数)" in usage_block)
check("README states =0 is auto",
      "OCAML_SA_JOBS=0 为 auto" in usage_block)
check("README states misspelled JOBS fails loudly",
      "写错响亮 exit 2" in usage_block)

check("README scripts index lists this audit",
      "scripts/jobs_default_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/jobs_default_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
