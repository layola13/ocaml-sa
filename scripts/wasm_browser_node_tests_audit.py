#!/usr/bin/env python3
"""Audit: the wasm-browser node tests actually run in CI.

scripts/wasm-browser is the browser skeleton for web ococ
(Worker plus OPFS, no SharedArrayBuffer): contract, fetch,
gate, host-glue, main, opfs-fs, opfs-probe, protocol, query,
sleep, worker, worker-run and ci-chrome modules, with
thirteen node test
files over them (1051 checks in total when wired).  Until
2026-12-31 ci.yml never ran any of them -- the wasm-ci tests
were wired the same day, these were not -- and no audit
referenced the test files, so a browser-boundary drift the
tests catch would sail through every gate while the Chrome
BROWSER_OK proof is still owed.  Red probe 2026-12-31:
DEFAULT_TIMEOUT_MS 120000 to 1 in query.mjs made main.test
fail (timer armed at query timeout, rc=1) while
scripts_catalog stayed green and CI, which never invoked
the test, would have stayed green too.

Pinned, 2026-12-31:
- the *.test.mjs roster in scripts/wasm-browser is exactly
  the thirteen named tests, each carrying its n/n summary
  marker and a nonzero exit on failure, so a new test file
  cannot land unwired and a summary cannot quietly stop
  reporting the count;
- ci.yml sets up Node 24 exactly once (setup-node@v4)
  before the Static audits step, and that step runs each
  test exactly once with --expose-gc, in roster order,
  after the wasm-ci tests and before the OCaml install
  step -- seconds-fast, no toolchain needed;
- the subjects under test all exist beside the tests;
- entry.test.mjs pins its own check count (EXPECTED_CHECKS
  89, guard before the summary): it pins the other twelve
  counts via the README, but a deleted check in entry itself
  shrank 85 to 84 still exiting 0 (red probe 2026-12-31);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/wasm_browser_node_tests_audit.py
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


BROWSER = os.path.join(ROOT, "scripts", "wasm-browser")
ROSTER = ["ci-chrome.test.mjs", "contract.test.mjs",
          "entry.test.mjs",
          "fetch.test.mjs", "gate.test.mjs",
          "host-glue.test.mjs", "main.test.mjs",
          "opfs-fs.test.mjs", "opfs-probe.test.mjs",
          "protocol.test.mjs", "query.test.mjs",
          "sleep.test.mjs", "worker-run.test.mjs"]
roster = sorted(f for f in os.listdir(BROWSER)
                if f.endswith(".test.mjs"))
check("test roster exact", roster == ROSTER, repr(roster))

SUMMARIES = {
    "ci-chrome.test.mjs":
        'console.log("ci-chrome.test " + (n - bad) + "/" + n);',
    "contract.test.mjs": "contract.test FAIL ${bad}/${n}",
    "entry.test.mjs": 'console.log("entry.test ok " + n + "/" + n);',
    "fetch.test.mjs": '"fetch.test: " + (n - bad) + "/" + n + " ok"',
    "gate.test.mjs": "console.log(`gate.test ${n - bad}/${n}`);",
    "host-glue.test.mjs": "host-glue.test FAIL ${bad}/${n}",
    "main.test.mjs": "main.test FAIL ${bad}/${n}",
    "opfs-fs.test.mjs":
        '"opfs-fs self-test: " + (checks - fails) + "/" + checks',
    "opfs-probe.test.mjs":
        '"opfs-probe.test: " + (n - bad) + "/" + n + " ok"',
    "protocol.test.mjs":
        'console.log(n - bad + "/" + n + " protocol checks passed");',
    "query.test.mjs": '"query.test: " + (n - bad) + "/" + n + " ok"',
    "sleep.test.mjs":
        'console.log("sleep.test " + n + "/" + n + " PASS");',
    "worker-run.test.mjs":
        "console.log(`worker-run.test ${n - bad}/${n}`);",
}
EXITS = {
    "ci-chrome.test.mjs": "if (bad) process.exit(1);",
    "contract.test.mjs": "process.exit(bad ? 1 : 0);",
    "entry.test.mjs": 'throw new Error("FAIL " + name);',
    "fetch.test.mjs": "if (bad) process.exit(1);",
    "gate.test.mjs": "if (bad) process.exit(1);",
    "host-glue.test.mjs": "process.exit(bad ? 1 : 0);",
    "main.test.mjs": "process.exit(bad ? 1 : 0);",
    "opfs-fs.test.mjs": "if (fails) process.exit(1);",
    "opfs-probe.test.mjs": "if (bad) process.exit(1);",
    "protocol.test.mjs": "if (bad) process.exit(1);",
    "query.test.mjs": "if (bad) process.exit(1);",
    "sleep.test.mjs": 'throw new Error("FAIL " + name);',
    "worker-run.test.mjs": "if (bad) process.exit(1);",
}
for name in ROSTER:
    text = read(os.path.join("scripts", "wasm-browser", name))
    check("%s summary marker exact" % name,
          SUMMARIES[name] in text)
    if EXITS[name] is not None:
        check("%s nonzero exit on failure" % name,
              EXITS[name] in text)

for subject in ("ci-chrome.mjs", "contract.mjs",
                "fetch.mjs", "gate.mjs",
                "host-glue.mjs", "main.mjs", "opfs-fs.mjs",
                "opfs-probe.mjs", "protocol.mjs", "query.mjs",
                "sleep.mjs", "worker.mjs", "worker-run.mjs",
                "index.html", "README.md"):
    check("subject %s exists" % subject,
          os.path.isfile(os.path.join(BROWSER, subject)))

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
              and "scripts/wasm-browser/" in line]
check("ci node test lines exact and in order",
      node_lines == ["node --expose-gc scripts/wasm-browser/" + name
                     for name in ROSTER],
      repr(node_lines))
check("browser tests after wasm-ci tests, before OCaml install",
      ci.index("node --expose-gc scripts/wasm-ci/run-mem-lib.test.mjs")
      < ci.index("node --expose-gc scripts/wasm-browser/"
                 "contract.test.mjs")
      < ci.index("- name: Install OCaml 4.14.1 and dune"))
check("every roster test wired exactly once",
      all(ci.count("scripts/wasm-browser/" + name) == 1
          for name in ROSTER))
entry = read("scripts/wasm-browser/entry.test.mjs")
check("entry.test pins its own check count before summary",
      "const EXPECTED_CHECKS = 89;" in entry
      and 0 < entry.index("const EXPECTED_CHECKS = 89;")
      < entry.rindex("entry.test ok")
      and "n !== EXPECTED_CHECKS" in entry)
check("README scripts index lists this audit",
      "scripts/wasm_browser_node_tests_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/wasm_browser_node_tests_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
