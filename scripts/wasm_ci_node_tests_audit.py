#!/usr/bin/env python3
"""Audit: the wasm-ci node tests actually run in CI.

scripts/wasm-ci holds the evidence producers for the WASM
memory readings (host.mjs, run-mem.mjs, stream-probe.mjs,
run-mem-lib.mjs) and three node test files over them
(host.test.mjs, entry.test.mjs, run-mem-lib.test.mjs).
Until 2026-12-31 ci.yml never ran any of them: no node step,
no audit referenced the test files, so a host/run-mem drift
that the tests catch would sail through every gate.  Red
probe 2026-12-31: weakening parseStreamProbeArgs to accept
extra args made run-mem-lib.test fail (rc=1) while
scripts_catalog, ci_audit_wiring, workflow_surface and
python_source_surface all stayed green -- and CI, which
never invoked the test, would have stayed green too.

Pinned, 2026-12-31:
- the *.test.mjs roster in scripts/wasm-ci is exactly the
  three named tests, each ending in its n/n summary line,
  so a new test file cannot land unwired and a summary
  cannot quietly stop reporting the count; each test also
  pins EXPECTED_CHECKS (85/1320/122) guarded before the
  summary, because the n/n alone let a deleted check shrink
  the gate silently (entry 85 -> 84 exited 0, red probe
  2026-12-31);
- ci.yml sets up Node 24 exactly once (setup-node@v4,
  same major as the probe workflow) before the Static
  audits step, and that step runs each test exactly once
  with --expose-gc, in roster order, before the OCaml
  install step -- the tests are seconds-fast and need no
  toolchain, so they fail fast with the static audits;
- the subjects under test (host.mjs, run-mem.mjs,
  stream-probe.mjs, run-mem-lib.mjs) all exist beside the
  tests;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/wasm_ci_node_tests_audit.py
"""
import os
import re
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
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


WASM_CI = os.path.join(ROOT, "scripts", "wasm-ci")
roster = sorted(f for f in os.listdir(WASM_CI)
                if f.endswith(".test.mjs"))
check("test roster exact",
      roster == ["entry.test.mjs", "host.test.mjs",
                 "run-mem-lib.test.mjs"],
      repr(roster))

SUMMARIES = {
    "entry.test.mjs": 'console.log("entry.test ok " + n + "/" + n);',
    "host.test.mjs": 'console.log("host " + n + "/" + n + " ok");',
    "run-mem-lib.test.mjs":
        'console.log("run-mem-lib.test " + n + "/" + n + " PASS");',
}
for name in roster:
    text = read(os.path.join("scripts", "wasm-ci", name))
    check("%s summary line exact" % name,
          text.rstrip("\n").splitlines()[-1] == SUMMARIES[name])

# Check counts pinned in each test (2026-12-31): the n/n summary
# alone let a deleted check shrink the gate silently -- entry
# 85 -> 84 still exited 0 in the red probe.  The browser tests
# pin counts via README; these three pin EXPECTED_CHECKS in
# file, guarded before the summary, and the values are pinned
# here so lowering one to match a deletion is a visible edit.
EXPECTED_CHECKS = {
    "entry.test.mjs": 85,
    "host.test.mjs": 1320,
    "run-mem-lib.test.mjs": 122,
}
for name in roster:
    text = read(os.path.join("scripts", "wasm-ci", name))
    check("%s EXPECTED_CHECKS pinned" % name,
          ("const EXPECTED_CHECKS = %d;" % EXPECTED_CHECKS[name])
          in text
          and "if (n !== EXPECTED_CHECKS)" in text
          and text.index("if (n !== EXPECTED_CHECKS)")
          < text.index(SUMMARIES[name]))

for subject in ("host.mjs", "run-mem.mjs", "stream-probe.mjs",
                "run-mem-lib.mjs"):
    check("subject %s exists" % subject,
          os.path.isfile(os.path.join(WASM_CI, subject)))

ci = read(".github/workflows/ci.yml")
check("ci setup-node v4 exactly once",
      ci.count("- uses: actions/setup-node@v4") == 1)
check("ci node-version 24 exactly once",
      re.findall(r'node-version: "(\d+)"', ci) == ["24"])
check("setup-node before static audits",
      0 < ci.index("- uses: actions/setup-node@v4")
      < ci.index("- name: Static audits"))
node_lines = [line.strip() for line in ci.splitlines()
              if line.strip().startswith("node ")
              and "scripts/wasm-ci/" in line]
check("ci node test lines exact and in order",
      node_lines == [
          "node --expose-gc scripts/wasm-ci/entry.test.mjs",
          "node --expose-gc scripts/wasm-ci/host.test.mjs",
          "node --expose-gc scripts/wasm-ci/run-mem-lib.test.mjs"],
      repr(node_lines))
check("node tests inside static step, before OCaml install",
      ci.index("- name: Static audits")
      < ci.index("node --expose-gc scripts/wasm-ci/entry.test.mjs")
      < ci.index("- name: Install OCaml 4.14.1 and dune"))
check("every roster test wired exactly once",
      all(ci.count("scripts/wasm-ci/" + name) == 1
          for name in roster))
check("README scripts index lists this audit",
      "scripts/wasm_ci_node_tests_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/wasm_ci_node_tests_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
