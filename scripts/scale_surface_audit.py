#!/usr/bin/env python3
"""Audit: test/scale.py's scale-shape contract is claimed.

test/scale.py is the gate for the shapes a large real program has:
2000-entry tables, a 3000-piece folded snapshot, a dead table
eliminated whole, 700 initialization chunks in one unit, 130
units, a giant constrained submodule with include/open structures,
and an exception mid-submodule -- each run against stock 4.14.1
with every generated function under 2000 lines and main under
600 where segments must carry it.  No audit pinned those
assertions (README only lists the file).  Red probe 2026-12-31:
deleting the dead-table check and both main < 600 checks (9 to 6
check call sites) left the file compiling with no total gate --
check() only collected failures, so the scale claims could
shrink and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and EXPECTED_TOTAL 17 with the counter in
  check() and the case-total gate before the summary;
- run_case anchors (stock build, stdout/rc compare, largest
  function <= 2000, project via ocamldep -sort);
- big fixture sizes (2000 pairs, 500 floats, 400 order, 600 cap,
  10x200 nested, 3000 pieces, 400 chain, 500 raising) and the
  snapshot-const longest-line check;
- dead table, 700 chunks, 130 units anchors with segment and
  main < 600 checks;
- submodule fixture (500 inner, 200 Deep, 300 include, 300 open,
  signature items) and chunk-count check;
- mid-submodule exception fixture (400 items, failwith at 250);
- summary line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/scale_surface_audit.py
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


text = read("test/scale.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The scale shapes a large real program '
                      'has and a corpus does not.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import re", "import shutil",
          "import subprocess", "import sys"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work", "scale")'
      in code)
check("EXPECTED_TOTAL 17 and counter exact",
      "EXPECTED_TOTAL = 17" in code
      and "checks = [0]" in code
      and "checks[0] += 1" in code)
check("check call sites exact",
      re.findall(r'check\("([a-z_]+)"', text)
      == ["big", "dead", "chunks", "chunks", "many", "many",
          "submodule"])
check("run_case anchors exact",
      'stock = subprocess.run(["ocamlc", "-o", "stock"] + files, '
      'cwd=d,' in text
      and '["ocamldep", "-sort"]' in text
      and "got.stdout == want.stdout and "
          "got.returncode == want.returncode" in text
      and "worst[1] <= 2000" in text
      and 'not line.startswith("@const")' in text)
check("five run_case names exact",
      re.findall(r'run_case\("([a-z_]+)"', text)
      == ["big", "chunks", "many", "submodule", "submodule_exn"])
check("big fixture sizes exact",
      "for i in range(2000)" in text
      and "for i in range(500)" in text
      and "for i in range(400)" in text
      and "for i in range(600)" in text
      and "for i in range(3000)" in text
      and "longest > 40000" in text)
check("dead table anchor exact",
      '"array_fill" not in open(os.path.join(WORK, "dead.sa"))'
      ".read()" in text
      and "a dead 2000-entry table survived elimination" in text)
check("chunks and many anchors exact",
      "for i in range(1, 700)" in text
      and "for i in range(130)" in text
      and text.count('n.startswith("ocaml_init_segment_")') == 2
      and text.count('funcs["main"] < 600') == 2)
check("submodule fixture exact",
      "for i in range(1, 500)" in text
      and "for i in range(1, 200)" in text
      and text.count("for i in range(1, 300)") == 2
      and '"val f450 : int -> int"' in text
      and 'n.startswith("ocaml_init_Submodule_")' in text
      and "len(chunks) >= 4" in text)
check("mid-submodule exception fixture exact",
      "for i in range(1, 400)" in text
      and 'failwith \\"mid\\"' in text)
check("case-total gate exact",
      "if checks[0] != EXPECTED_TOTAL:" in code
      and 'failures.append(f"case total {checks[0]} != '
          '{EXPECTED_TOTAL}")' in code)
check("summary and exit exact",
      'print("scale: big tables, a folded snapshot, aliases, '
      '700 chunks in "' in text
      and "sys.exit(1)" in code)
check("README scripts index lists this audit",
      "scripts/scale_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/scale_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
