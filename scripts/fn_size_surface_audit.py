#!/usr/bin/env python3
"""Audit: test/fn_size.py's single-function size gate is claimed.

test/fn_size.py checks every .sa the test run generated: sci
warns past 2000 lines in one function and refuses past 5000 on
purpose, staying under it is the frontend's job (split by unit,
outline past a line budget), and the gate checks the result
rather than trusting the mechanism so an unknown shape turns
the suite red instead of handing the backend a function it
must reject.  No audit referenced it.  Red probe 2026-12-31:
raising LIMIT 2000 to 5000 and widening the over test to
n > LIMIT * 2 left gitignore, script_surface,
python_source_surface, gate_coverage and ci_audit_wiring all
green -- the gate could silently stop enforcing the frontend
split discipline, and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring claim lines and import surface exactly;
- HERE path and LIMIT = 2000 exactly (the sci warn line, not
  the 5000 refuse line);
- functions() boundaries: @const/@extern close the current
  function, @name( opens one at n=1, blank and // comment
  lines do not count, trailing function flushed at EOF;
- main() scans test/_work/**/*.sa recursively, sorted;
- worst tracking and over collection at n > LIMIT exactly,
  paths relative to HERE;
- over list printed sorted descending with the over: shape;
- summary line shape with total, file count, largest and
  limit; exit 1 iff over is non-empty;
- empty gate fails loudly: zero .sa files or zero functions
  under test/_work prints the checked-nothing FAIL and exits
  1 (red probe 2026-12-31: 0 functions in 0 files exited 0,
  so a cleaned or drifted _work turned the gate into a no-op
  while the suite stayed green);
- coverage floors MIN_FILES = 100 and MIN_FUNCTIONS = 50000:
  the zero-only check still passed on a single leftover .sa
  (red probe 2026-12-31: 746 functions in 1 file exited 0,
  against full runs of 161-164 files and 137872-151467
  functions), so below-floor coverage prints the
  checked-too-little FAIL with both counts and exits 1;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/fn_size_surface_audit.py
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


text = read("test/fn_size.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Single-function size gate over every '
                      '.sa the test run generated.'
      and "sci warns past 2000 lines in one function and "
          "refuses past 5000," in text
      and "staying under it is the frontend's job" in text
      and "turn the suite red, not hand the backend a" in text)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import glob", "import os", "import re", "import sys"])
check("HERE and LIMIT exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and "LIMIT = 2000" in code
      and "LIMIT = 5000" not in text)
check("functions signature and state exact",
      "def functions(path):" in code
      and "cur, n, out = None, 0, []" in code
      and "for line in open(path):" in code)
check("@const/@extern close current function exact",
      'if line.startswith(("@const", "@extern")):' in code
      and code.count("out.append((n, cur))") == 3
      and code.count("cur = None") == 1)
check("function open regex and count start exact",
      'm = re.match(r"^@([A-Za-z0-9_]+)\\(", line)' in code
      and "cur, n = m.group(1), 1" in code)
check("blank and comment lines do not count exact",
      "elif cur and line.strip() and not "
      'line.strip().startswith("//"):' in code
      and "n += 1" in code)
check("trailing function flushed, list returned exact",
      code[code.index("return out") - 2] == "if cur:"
      and "return out" in code)
check("main scans test/_work sa recursively sorted exact",
      "def main():" in code
      and 'paths = sorted(glob.glob(os.path.join(HERE, "test", '
          '"_work", "**", "*.sa"),' in code
      and "recursive=True))" in code)
check("worst and over tracking exact",
      'worst = (0, "", "")' in code
      and "over = []" in code
      and "total = 0" in code
      and "total += 1" in code
      and "if n > worst[0]:" in code
      and "worst = (n, name, os.path.relpath(path, HERE))"
          in code)
check("over threshold is n > LIMIT exact",
      "if n > LIMIT:" in code
      and "over.append((n, name, os.path.relpath(path, HERE)))"
          in code
      and "LIMIT * " not in text)
check("over printed sorted descending exact",
      "for n, name, path in sorted(over, reverse=True):" in code
      and 'print(f"  over: {name} has {n} lines in {path}")'
          in code)
check("summary line shape exact",
      'print(f"fn-size: {total} functions in {len(paths)} '
      'files, "' in code
      and 'f"largest {worst[1]} at {worst[0]} lines '
          '({worst[2]}), "' in code
      and 'f"limit {LIMIT}")' in code)
check("coverage floors exact",
      "MIN_FILES = 100" in code
      and "MIN_FUNCTIONS = 50000" in code
      and "137872-151467" in text)
check("below-floor gate fails loudly exact",
      "if len(paths) < MIN_FILES or total < MIN_FUNCTIONS:"
          in code
      and 'print(f"fn-size: FAIL only {total} functions in "'
          in code
      and 'f"coverage floors {MIN_FUNCTIONS} functions / "'
          in code
      and 'f"to mean anything")' in code
      and code.count("return 1") == 1)
check("exit shape exact",
      "return 1 if over else 0" in code
      and code[-2] == 'if __name__ == "__main__":'
      and code[-1] == "sys.exit(main())")
check("README scripts index lists this audit",
      "scripts/fn_size_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/fn_size_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
