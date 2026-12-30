#!/usr/bin/env python3
"""Audit: test/stdlib_sweep.py's coverage claim is claimed.

test/stdlib_sweep.py enumerates the vendored stdlib .mli surface
(1363 values), runs a sample case per covered name (1342) against
stock 4.14.1 byte-for-byte, and records the 21 uncovered names in
UNCOVERED with reasons.  No audit referenced the harness itself.
Red probe 2026-12-31: main()'s return code only looked at line
matching and both exit codes, so deleting a case merely added an
"uncovered" print and stayed green, dropping a module from
MODULES shrank both sides of the coverage fraction, and a CASES
key outside the enumerated surface silently never ran.

Pinned, 2026-12-31:
- EXPECTED_SURFACE=1363, EXPECTED_COVERED=1342,
  EXPECTED_UNCOVERED=21 in the harness, and the live enumerated
  surface, covered set and missing set match those totals;
- the count gate runs in main() before anything builds and
  refuses (return 1) on any total drift, an uncovered name with
  no recorded reason, a stale UNCOVERED entry, or an orphan
  CASES key;
- MODULES (31) and SIGNATURES (13) roster sizes exact, so the
  enumeration cannot shrink by dropping a module quietly;
- every UNCOVERED entry carries a non-empty reason and the
  missing set equals the UNCOVERED key set exactly;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/stdlib_sweep_surface_audit.py
"""
import importlib.util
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


text = read("test/stdlib_sweep.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1].startswith('"""Function-level differential sweep'))
check("expected totals pinned in harness",
      "EXPECTED_SURFACE = 1363" in code
      and "EXPECTED_COVERED = 1342" in code
      and "EXPECTED_UNCOVERED = 21" in code)
check("count gate before build exact",
      any("sweep count gate FAIL" in l for l in code)
      and "orphans = [n for n in CASES if n not in names]" in code
      and "unrecorded = [n for n in missing if n not in UNCOVERED]"
          in code
      and "stale_early = [n for n in UNCOVERED if n not in missing]"
          in code
      and text.index("sweep count gate FAIL")
          < text.index("compile.sh"))
check("gate refusal returns 1",
      "or orphans or unrecorded or stale_early):" in code)

spec = importlib.util.spec_from_file_location(
    "stdlib_sweep", os.path.join(ROOT, "test", "stdlib_sweep.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
names = mod.surface()
covered = [n for n in names if n in mod.CASES]
missing = [n for n in names if n not in mod.CASES]

check("live surface total matches pin",
      len(names) == mod.EXPECTED_SURFACE == 1363,
      "%d" % len(names))
check("live covered total matches pin",
      len(covered) == mod.EXPECTED_COVERED == 1342,
      "%d" % len(covered))
check("live uncovered total matches pin",
      len(missing) == mod.EXPECTED_UNCOVERED == 21,
      "%d" % len(missing))
check("no orphan cases", all(n in names for n in mod.CASES))
check("missing set equals UNCOVERED keys",
      set(missing) == set(mod.UNCOVERED))
check("every uncovered reason non-empty",
      all(isinstance(v, str) and v.strip()
          for v in mod.UNCOVERED.values()))
check("modules roster size exact", len(mod.MODULES) == 31)
check("signatures roster size exact", len(mod.SIGNATURES) == 13)
check("covered plus uncovered equals surface",
      len(covered) + len(missing) == len(names))
check("README scripts index lists this audit",
      "scripts/stdlib_sweep_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/stdlib_sweep_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
