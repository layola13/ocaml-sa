#!/usr/bin/env python3
"""Audit: test/dce.py's elimination gate is claimed.

test/dce.py is the dead-code elimination gate: fifteen shapes
(closures in blocks, functors, first-class packages, exception
identifiers, initialization effects, outlined data, loops that
must not be called pure, unix roots and kin) each match stock
4.14.1 and prove the dead names are absent from the .sa, the
shadow-frame/entry checkers are themselves exercised against
counterexamples, deep recursion past the shadow limit raises an
uncaught Stack_overflow, and a global-scanning helper turns
slot elimination off loudly.  No audit referenced it.  Red probe
2026-12-31: deleting the unix_roots case left scripts_catalog,
gate_coverage, ci_audit_wiring, python_source_surface and
workflow_surface all green, and the summary only reports
len(CASES) -- the gate could silently lose a shape, or the
overflow/guard sections, and still read green.

The fix pins EXPECTED_CASES = 15 in test/dce.py, checked at the
top of main() before any case runs.

Pinned, 2026-12-31:
- shebang, docstring claim and import surface exactly;
- HERE/WORK paths and EXPECTED_CASES = 15 exactly;
- CASES roster exact: the fifteen names in order;
- count gate shape at the top of main();
- both counterexample suites defined and called from main();
- per-case loop: sorted roster, compile.sh build, stock
  stdout/exit differential, absent/present needles, shadow
  frames/outlined/shared each required nonzero;
- overflow section: outlined deep entry, raised stack,
  exit 2 with Stack_overflow on stderr;
- guard section: spliced global-scanning helper, loud
  warning naming it, slots not deleted anyway;
- failure shape and success summary exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dce_surface_audit.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

CASE_NAMES = ["dead_fn", "init_effect", "closures_in_blocks",
              "functors", "first_class", "map_set", "exceptions",
              "rec_lazy", "dead_data", "runtime_roots",
              "loop_not_pure", "marshal_closure", "weak_finalise",
              "dead_closure_local", "unix_roots"]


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


text = read("test/dce.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Dead-code elimination, tested where '
                      'it could be wrong.'
      and "deleting\nsomething live" in text
      and "A pass that\nkept everything would pass the first "
          "half alone." in text)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import re", "import subprocess",
          "import sys"])
check("HERE WORK and EXPECTED_CASES exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work", "dce")'
          in code
      and "EXPECTED_CASES = 15" in code)
tree = ast.parse(text)
roster = []
for node in tree.body:
    if isinstance(node, ast.Assign) \
            and getattr(node.targets[0], "id", "") == "CASES":
        roster = [k.value for k in node.value.keys]
check("CASES roster exact", roster == CASE_NAMES,
      "roster=%r" % (roster,))
check("count gate at top of main exact",
      "if len(CASES) != EXPECTED_CASES:" in code
      and 'fails.append(f"case total {len(CASES)} != '
          '{EXPECTED_CASES}")' in code
      and code.index("if len(CASES) != EXPECTED_CASES:")
          < code.index("check_reload_counterexamples(fails)"))
check("counterexample suites defined and called exact",
      "def check_reload_counterexamples(fails):" in code
      and "def check_entry_counterexamples(fails):" in code
      and "check_reload_counterexamples(fails)" in code
      and "check_entry_counterexamples(fails)" in code
      and "def check_shadow_frames(name, sa, fails):" in code)
check("per-case loop exact",
      "for name, (source, absent, present) in "
      "sorted(CASES.items()):" in code
      and 'build = run([os.path.join(HERE, "compile.sh"), '
          'path, "-o",' in code
      and 'fails.append(f"{name}: build failed\\n'
          '{build.stderr.decode()[-500:]}")' in code)
check("stock differential exact",
      "if got.stdout != ref.stdout or "
      "got.returncode != ref.returncode:" in code
      and '"unix.cma", path] if "Unix." in source' in text)
check("absent and present needles exact",
      "for needle in absent:" in code
      and 'fails.append(f"{name}: {needle!r} survived '
          'elimination")' in code
      and "for needle in present:" in code
      and 'fails.append(f"{name}: {needle!r} missing from '
          'the .sa")' in code)
check("shadow frames outlined shared nonzero exact",
      "check_shadow_frames(name, sa, fails)" in code
      and "if frames == 0:" in code
      and "if outlined == 0:" in code
      and "if shared == 0:" in code)
check("overflow section exact",
      'over = os.path.join(WORK, "shadow_overflow.ml")' in code
      and 'if "ocaml_gc_shadow_push_st(v_shs, -" not in '
          'deep[:2000]:' in code
      and 'env = dict(os.environ, OCAML_SA_STACK_KB="1048576")'
          in code
      and "if got.returncode != 2 or "
          'b"Stack_overflow" not in got.stderr:' in code)
check("guard section exact",
      '"--no-dce", os.path.join(WORK, "dead_fn.ml"), "-o", full'
          in text
      and '"--dce-only", "--dce-stats", spliced, "-o",' in text
      and 'if "every global slot counts as live" not in err '
          'or "ocaml_evil_scan" not in err:' in code
      and 'fails.append("guard: slots were deleted anyway")'
          in code)
check("failure shape exact",
      "if fails:" in code
      and 'print("dce FAILED:")' in code
      and "sys.exit(1)" in code)
check("success summary exact",
      'print(f"dce: {len(CASES)} cases match stock, dead code '
      'absent where checked")' in code
      and code[-2] == 'if __name__ == "__main__":'
      and code[-1] == "main()")
check("README scripts index lists this audit",
      "scripts/dce_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/dce_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
