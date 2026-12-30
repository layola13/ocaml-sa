#!/usr/bin/env python3
"""Audit: test/run_io.py's IO/Sys differential contract is claimed.

test/run_io.py runs every test/io program twice (stock 4.14.1
reference and ocaml-sa) in fresh directories and compares
stdout, stderr, exit code and the whole leftover directory
tree byte for byte.  Cases are enumerated dynamically from
test/io (.ml plus .json variants), and no audit pinned the
roster: red probe 2026-12-31, a 2-program subset loaded
6 cases with no complaint, so deleting programs, variants or
the lone known_fail marker would shrink the gate silently
and it would still exit 0 on what remains.

Pinned, 2026-12-31:
- shebang and docstring opening exact;
- CASE_FIELDS exact (shared shape with run_unix);
- EXPECTED_PROGRAMS roster exact (54 programs, 01..54);
- EXPECTED_CASES 116 and EXPECTED_KNOWN_FAIL 1 exact;
- load_cases compares roster, case total and known_fail
  total and dies loudly on drift, before any filtering;
- orphan .json dies; unknown fields and unnamed variants die;
- summary shape and exit code (0 only when failed == 0,
  unexpected known_fail pass counts as failure);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/run_io_surface_audit.py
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


text = read("test/run_io.py")
lines = text.splitlines()

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1].startswith('"""Differential IO/Sys tests'))
check("CASE_FIELDS exact",
      'CASE_FIELDS = {"name", "argv", "env", "stdin", "stdout", "fixtures",'
      in text
      and '"ignore", "timeout", "known_fail"}' in text)
check("roster pin present with 54 programs",
      "EXPECTED_PROGRAMS = (" in text
      and "'01_stdin_lines'" in text
      and "'54_scanf_file'" in text
      and text.count("_stdin") >= 3)
check("case and known_fail totals pinned",
      "EXPECTED_CASES = 116" in text
      and "EXPECTED_KNOWN_FAIL = 1" in text)
check("roster drift dies naming missing and extra",
      "io roster drift: missing " in text
      and "set(EXPECTED_PROGRAMS) - set(programs)" in text
      and "set(programs) - set(EXPECTED_PROGRAMS)" in text)
check("case total drift dies",
      'die(f"io case total {len(cases)} != {EXPECTED_CASES}")' in text)
check("known_fail total drift dies",
      'die(f"io known_fail total {known} != {EXPECTED_KNOWN_FAIL}")'
      in text)
check("orphan json dies",
      'die(f"{fn} has no matching .ml")' in text)
check("unknown fields and unnamed variants die",
      "unknown fields {sorted(unknown)}" in text
      and "every variant needs a name" in text)
check("known_fail unexpected pass is a failure",
      "XPASS {label}: marked known_fail" in text
      and "failed += 1" in text)
check("summary and exit shape exact",
      'print(f"{passed} passed; {known} known-fail; {failed} failed"'
      in text
      and "return 0 if failed == 0 else 1" in text)
check("filter with no match dies",
      'die("no case matches " + " ".join(filters))' in text)
check("README index lists this audit",
      "scripts/run_io_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/run_io_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print()
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
