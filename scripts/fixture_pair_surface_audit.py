#!/usr/bin/env python3
"""Audit: paired fixtures stay paired (mli/ml, probe sa/out, snapshot).

Three fixture families in this tree only make sense in pairs, and
nothing pinned the pairing (found 2026-12-28). 16 tracked .mli
files (libraries 7, examples/project 1, test/projects 8) each sit
beside a same-stem .ml; test/unix_probes holds 11 .sa probes with
11 same-stem .out readings, gen.py generating six of them and
gen_gaps.py the other five, with run.sh / run_gaps.sh loop lists
matching their generator; test/snapshot is prog.ml plus the two
expected emissions prog.sa.expected and prog.dce.sa.expected,
named one by one in run_tests.sh. An orphaned .mli, a probe added
with .sa but no .out (or the reverse), a generator/run list drift,
or a renamed snapshot expectation would each surface only when
someone next runs the probes or the gate -- both need a build or a
backend, so under the memory gate they surface late.

Pinned, 2026-12-28:
- every tracked .mli has a tracked same-stem .ml beside it, and
  the .mli census stays at least the current 16;
- unix_probes .sa stems and .out stems are the same set, at
  least the current 11;
- gen.py / gen_gaps.py Prog names and render targets agree, are
  disjoint, and together are exactly the probe stem set;
- run.sh / run_gaps.sh loop lists match their generator's stems;
- test/snapshot holds exactly prog.ml and the two .expected
  files, and run_tests.sh names both expectations;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/fixture_pair_surface_audit.py
"""
import os
import re
import subprocess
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
tracked_set = set(tracked)

mlis = [f for f in tracked if f.endswith(".mli")]
check("mli census at least 16 (%d)" % len(mlis), len(mlis) >= 16)
orphans = [f for f in mlis if f[:-1] not in tracked_set]
check("every .mli has a same-stem .ml", orphans == [],
      "orphans %s" % orphans)

probe_sa = sorted(f[len("test/unix_probes/"):-3] for f in tracked
                  if f.startswith("test/unix_probes/")
                  and f.endswith(".sa"))
probe_out = sorted(f[len("test/unix_probes/"):-4] for f in tracked
                   if f.startswith("test/unix_probes/")
                   and f.endswith(".out"))
check("unix_probes sa/out stems pair up (%d)" % len(probe_sa),
      probe_sa == probe_out and len(probe_sa) >= 11,
      "sa %s out %s" % (probe_sa, probe_out))


def gen_stems(rel):
    src = read(rel)
    progs = sorted(re.findall(r'Prog\("([a-z0-9]+)"', src))
    renders = sorted(re.findall(r'"([a-z0-9]+)\.sa"', src))
    return progs, renders


gen_progs, gen_renders = gen_stems("test/unix_probes/gen.py")
gaps_progs, gaps_renders = gen_stems("test/unix_probes/gen_gaps.py")
check("gen.py Prog names match its render targets",
      gen_progs == gen_renders,
      "%s vs %s" % (gen_progs, gen_renders))
check("gen_gaps.py Prog names match its render targets",
      gaps_progs == gaps_renders,
      "%s vs %s" % (gaps_progs, gaps_renders))
check("the two generators are disjoint and cover every probe",
      not set(gen_progs) & set(gaps_progs)
      and sorted(gen_progs + gaps_progs) == probe_sa,
      "gen %s gaps %s probes %s" % (gen_progs, gaps_progs, probe_sa))


def run_stems(rel):
    lists = re.findall(r"for n in ([a-z0-9 ]+); do", read(rel))
    return [sorted(s.split()) for s in lists]


run_lists = run_stems("test/unix_probes/run.sh")
gaps_lists = run_stems("test/unix_probes/run_gaps.sh")
check("run.sh loops exactly the gen.py stems",
      run_lists and all(lst == gen_progs for lst in run_lists),
      "%s vs %s" % (run_lists, gen_progs))
check("run_gaps.sh loops exactly the gen_gaps.py stems",
      gaps_lists and all(lst == gaps_progs for lst in gaps_lists),
      "%s vs %s" % (gaps_lists, gaps_progs))

snapshot = sorted(f for f in tracked if f.startswith("test/snapshot/"))
check("test/snapshot is prog.ml plus the two expectations",
      snapshot == ["test/snapshot/prog.dce.sa.expected",
                   "test/snapshot/prog.ml",
                   "test/snapshot/prog.sa.expected"],
      "found %s" % snapshot)
run_tests = read("test/run_tests.sh")
check("run_tests.sh names both snapshot expectations",
      "prog.sa.expected" in run_tests
      and "prog.dce.sa.expected" in run_tests)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/fixture_pair_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/fixture_pair_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
