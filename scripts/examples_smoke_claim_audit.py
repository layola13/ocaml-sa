#!/usr/bin/env python3
"""Audit: README examples prose matches the smoke.sa exception.

README's examples section says every example builds with
compile.sh examples/<name>.ml and all of them are in the
test/run_tests.sh gate, byte-compared against stock 4.14.1.
The table's 30 rows match the 30 top-level .ml files, but
examples/ also holds smoke.sa: hand-written SA from the
first section (recursive fib, recursive i64 printing), not
in the table, not in run_tests.sh, and built with the
backend's check/build-asm, as docs/SA-NOTES.md records.
examples_catalog_audit.py already pins smoke.sa as the sole
hand-written .sa; the README prose was the part still
implying it is gated and compile.sh-built like the rest.

Pinned, 2026-12-28:
- the examples section names smoke.sa as the exception:
  hand-written SA, not a .ml example, not in the table or
  the gate, build command in docs/SA-NOTES.md;
- run_tests.sh really has no smoke.sa, and SA-NOTES really
  carries the build-asm command, so the prose stays true;
- the gated claim for the .ml examples stays in place, so
  the exception cannot hollow it out;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/examples_smoke_claim_audit.py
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
check("examples section: smoke.sa named as the exception",
      "例外是 examples/smoke.sa" in flat
      and "手写 SA" in flat
      and "不在上表、也不进门禁" in flat)
check("examples section: build command pointed at SA-NOTES",
      "编法记在 docs/SA-NOTES.md" in flat)
check("examples section: gated claim for .ml examples stays",
      "全部进了 test/run_tests.sh 门禁" in readme)

check("run_tests.sh really has no smoke.sa",
      "smoke.sa" not in read("test/run_tests.sh"))
check("SA-NOTES really carries the build-asm command",
      "build-asm examples/smoke.sa" in read("docs/SA-NOTES.md"))
check("smoke.sa still carries its hand-written marker",
      "hand-written SA smoke" in read("examples/smoke.sa")[:200])

check("README scripts index lists this audit",
      "scripts/examples_smoke_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/examples_smoke_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
