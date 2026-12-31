#!/usr/bin/env python3
"""Audit: readings-account's self-test is wired into ci.yml.

scripts/wasm-ci/readings-account.py is the probe workflow's
readings judge: it classifies the five Node runs by marker and
prints the memory deltas the WASM work is judged on.  It carries
an 94-check --self-test, but ci.yml never ran it, so a drifted
classification or delta formula would surface only inside a
probe round as a failed accounting or, worse, crossed rows.
Red probe 2026-12-31: flipping peakOverRelease to
release-minus-peak failed the self-test (rc 1) while
workflow_surface, scripts_catalog and ci_audit_wiring all
stayed green; the same probe also found python_source_surface
already red at HEAD, because readings-account.py's hyphenated
CLI name was never added to its exemption set.

Pinned, 2026-12-31:
- ci.yml's static-audit step runs the self-test exactly once;
- the probe workflow still accounts readings.env with the same
  script, so the tested judge is the shipped judge;
- the script still exposes --self-test and names its checks,
  and the self-test pins its count (EXPECTED_CHECKS 94, guard
  before the summary): a deleted expect shrank 61 to 60 still
  exiting 0 (red probe 2026-12-31);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/readings_account_wiring_audit.py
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
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


ci = read(".github/workflows/ci.yml")
probe = read(".github/workflows/ococ-wasm-v2-probe.yml")
script = read("scripts/wasm-ci/readings-account.py")

check("ci.yml runs the readings-account self-test exactly once",
      ci.count("python3 scripts/wasm-ci/readings-account.py"
               " --self-test") == 1)
check("self-test runs in the static-audit step, before OCaml install",
      0 < ci.find("readings-account.py --self-test")
      < ci.find("Install OCaml 4.14.1"))
check("probe accounts readings.env with the same script",
      'python3 scripts/wasm-ci/readings-account.py "$B/readings.env"'
      in probe)
check("script exposes --self-test",
      'argv == ["--self-test"]' in script
      and "def self_test():" in script)
check("self-test reports its check count",
      "readings-account self-test:" in script
      and "0 failures" in script)
check("self-test pins its check count before summary",
      "EXPECTED_CHECKS = 94" in script
      and 0 < script.index("EXPECTED_CHECKS = 94")
      < script.index("readings-account self-test:")
      and "checks != EXPECTED_CHECKS" in script)
check("marker classification still named",
      'MARKERS = ("LIFTOFF_ONLY", "MODULE_PROBE", "MODULE_LIFTOFF")'
      in script)
check("README scripts index lists this audit",
      "scripts/readings_account_wiring_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/readings_account_wiring_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
