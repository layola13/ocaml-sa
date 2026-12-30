#!/usr/bin/env python3
"""Audit: test/shape_projection.py's projection gate is claimed.

test/shape_projection.py is the gate for the DCE splice
projection: 13 seed/edit cases (hit, miss and nostate) each
rebuild against a seeded cache and compare output plus
partition index byte for byte against a fresh-cache build,
with the expected hit/miss asserted.  No audit referenced
the file beyond listing it.
Red probe 2026-12-31: clearing CASES still exited 0 with
1 passed (harness builds only), and shrinking to 4 cases
exited 0 with 5 passed -- nothing pinned the case total,
so the projection constraints could vanish and the gate
stayed green.  Fixed in the same change: EXPECTED_TOTAL
= 14 and a total mismatch appends a failure.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- EXPECTED_TOTAL exact (the empty-gate guard) and its check;
- the 13 cases present, in order, expect kinds exact;
- harness shape: dce.ml copied from bin/, ocamlc build,
  harness failure counted and returns 1;
- runner shape: seed, reuse and fresh runs, state file
  probed, hit/miss/nostate verdicts exact, output compared
  byte for byte against the fresh build;
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/shape_projection_surface_audit.py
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


text = read("test/shape_projection.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Shape projection audit: edits the '
      'leaf-literal test cannot reach.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import shutil", "import subprocess"])
check("expected total exact",
      "EXPECTED_TOTAL = 14" in code)
check("empty-gate guard exact",
      "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("cases exact in order",
      [l for l in code if l.startswith('add("')]
      == ['add("literal edit hits", (BASE0, BASE1),',
          'add("init load +16577 misses", (BASE0, BASE1),',
          'add("preamble comment edit misses", (BASE0, BASE1),',
          'add("bare call target swap misses", (BASE0, BASE1),',
          'add("bare call to assignment misses", (BASE0, BASE1),',
          'add("call target swap misses", (BASE0, BASE1),',
          'add("extern signature edit hits", (BASE0, BASE1),',
          'add("root operator swap hits", (BASE0, BASE1),',
          'add("body comment ref swap hits", (B0c, BASE1),',
          'add("body comment to code misses", (B0c, BASE1),',
          'add("export target swap has no state", (B0e, BASE1),',
          'add("const string ref swap misses", (B0m, BASE1),',
          'add("branch label swap hits", (B0b, BASE1),'])
check("expect kinds exact",
      [l.rsplit(", ", 1)[-1] for l in code
       if l.endswith((', "hit")', ', "miss")', ', "nostate")'))
       or l in ('"hit")', '"miss")', '"nostate")')]
      == ['"hit")', '"miss")', '"miss")', '"miss")', '"miss")',
          '"miss")', '"hit")', '"hit")', '"hit")', '"miss")',
          '"nostate")', '"miss")', '"hit")'])
check("harness builds from bin dce exact",
      'shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),' in code
      and '["ocamlc", "-I", WORK, "-o", harness, "unix.cma",' in code
      and 'check("harness builds", r.returncode == 0, '
      'r.stderr[-300:])' in code)
check("runner seed reuse fresh exact",
      "for name, seed, edited, expect in CASES:" in code
      and "r0 = run(reuse, seed)" in code
      and "r1 = run(reuse, edited)" in code
      and "r2 = run(fresh, edited)" in code)
check("verdicts exact",
      'verdict = "dce splice: hit" in err' in code
      and 'verdict = "projection changed" in err' in code
      and 'verdict = not state and "no saved state" in err' in code)
check("byte comparison exact",
      "and r2.returncode == 0 and r1.stdout == r2.stdout" in code)
check("summary and exit exact",
      'print("shape-projection: %d passed, %d failed"' in code
      and "return 1 if failed else 0" in code)
check("README scripts index lists this audit",
      "scripts/shape_projection_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/shape_projection_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
