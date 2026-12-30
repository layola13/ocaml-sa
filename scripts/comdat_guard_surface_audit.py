#!/usr/bin/env python3
"""Audit: test/comdat_guard.py's ELF guard gate is claimed.

test/comdat_guard.py is the gate for split_units'
check_object_elf admitting only the exact backend COMDAT shape
(.text.sa_pr_* stubs, .text.sa_f_* function sections,
.rodata.sa_k_<md5> const groups) and refusing everything else:
1 accepted shape plus 4 refusals, each assembled with GNU as
and run through the guard itself.  No audit referenced the
file beyond listing it.
Red probe 2026-12-31: running zero cases still exited 0 with
0 passed -- nothing pinned the case total, so the refusal
surface could vanish and the gate stayed green.  Fixed in the
same change: EXPECTED_TOTAL = 5 and a total mismatch appends
a failure.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- split_units loaded from scripts/ by path;
- EXPECTED_TOTAL exact (the empty-gate guard) and its check;
- the const-group name K exact;
- the 5 cases present, in order, accept flags exact;
- runner shape: GNU as per case, as failure counted, guard
  called with the object bytes, SystemExit means refused,
  verdict compared to the case flag exactly;
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/comdat_guard_surface_audit.py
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


text = read("test/comdat_guard.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""ELF guard: backend COMDAT/function '
      'sections, constrained.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import importlib.util", "import os",
          "import subprocess", "import sys", "import tempfile"])
check("split_units loaded by path exact",
      '"su", os.path.join(HERE, "scripts", "split_units.py"))'
      in code
      and "spec.loader.exec_module(su)" in code)
check("expected total exact",
      "EXPECTED_TOTAL = 5" in code)
check("empty-gate guard exact",
      "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("const-group name exact",
      'K = "sa_k_0123456789abcdef0123456789abcdef"' in code)
check("cases exact in order with flags",
      [l for l in code if l.startswith('("')]
      == ['("comdat stub + function section + const group '
          'accepted", True,',
          '("unknown allocatable section refused", False, '
          '["foo"], """',
          '("writable sa_k refused", False, ["foo"], """',
          '("sa_k without COMDAT group refused", False, '
          '["foo"], """',
          '("sa_pr without COMDAT group refused", False, '
          '["foo"], """'])
check("runner assembles with GNU as exact",
      "for name, accept, funcs, asm in CASES:" in code
      and 'r = subprocess.run(["as", src, "-o", obj],' in code
      and 'check(name, False, "as failed: " + r.stderr[:200])'
      in code)
check("guard verdict exact",
      'su.check_object_elf("case", open(obj, "rb").read(),'
      in code
      and "except SystemExit:" in code
      and "check(name, got == accept)" in code)
check("summary and exit exact",
      'print("%d passed, %d failed" % (passed, len(failed)))'
      in code
      and "sys.exit(1 if failed else 0)" in code)
check("README scripts index lists this audit",
      "scripts/comdat_guard_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/comdat_guard_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
