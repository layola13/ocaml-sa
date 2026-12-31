#!/usr/bin/env python3
"""Audit: test/cli_harness.py's differential shape is the claimed one.

test/cli_harness.py runs the AI-style CLI programs in test/cli
against stock 4.14.1: same fixture in two fresh sandboxes, stdout,
stderr, exit code and the whole directory afterwards must match.
No audit referenced it.  Red probe 2026-12-31: dropping tree(box)
from the compared tuple, deleting the tree program from RUNS, and
making main return 0 unconditionally left test_catalog,
scripts_catalog, python_source_surface, gate_coverage and
ci_audit_wiring all green -- the harness could silently stop
checking file effects, lose a program, or never fail, and nothing
would say so.

Pinned, 2026-12-31:
- shebang, docstring claim lines and import surface exactly;
- HERE/WORK paths exactly;
- FIXTURE dict exactly (eight files, byte content via literal
  eval), RUNS dict exactly (six programs, argv lists), and the
  test/cli/*.ml set equals the RUNS keys;
- sandbox() wipes then writes the fixture; tree() reads every
  file as bytes keyed by relative path;
- build goes through compile.sh, a build failure prints the
  tails, counts as failed and continues; the stock reference is
  ocamlc with check=True;
- each run gets a fresh sandbox per side, cwd inside it,
  capture_output with timeout=30, argv[0] normalised to PROG in
  both streams, and the compared tuple is exactly (stdout,
  stderr, returncode, tree);
- a mismatch counts failed and diffs the four labelled parts;
- roster count gate: EXPECTED_PROGRAMS=6 and EXPECTED_RUNS=14
  (wc 2 + log_filter 3 + csv_sum 1 + tree 1 + replace 3 +
  top_words 4), checked in main() before any build so a deleted
  program or run fails at runtime, not only in this audit (red
  probe 2026-12-31: deleting the top_words --version run left
  13 runs, py_compile clean, and no runtime total to trip);
- summary line and return 1 if failed else 0; __main__ guard;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/cli_harness_surface_audit.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

FIXTURE = {
    "a.txt": "the cat sat\non the mat\nthe dog watched the cat\n",
    "b.txt": "one two\nthree\n",
    "app.log": "DEBUG starting up\nINFO ready\nWARN disk is nearly full\n"
               "ERROR connection refused\nINFO retrying\n"
               "this line has no level\nERROR giving up\n",
    "sales.csv": "name,category,amount\napples,fruit,12.50\n"
                 "pears,fruit,3.25\nnails,hardware,40\n"
                 "screws,hardware,not-a-number\nbroken,row\n"
                 "plums,fruit,0.1\n",
    "notes.txt": "the cat and the dog\nthe cat slept\nCATS everywhere\n",
    "src/main.ml": "let () = print_endline \"hi\"\n",
    "src/lib/util.ml": "let id x = x\n" * 200,
    "src/README": "readme\n" * 50,
}
RUNS = {
    "wc": [["a.txt"], ["a.txt", "b.txt", "missing.txt"]],
    "log_filter": [["app.log"], ["-l", "WARN", "app.log"],
                   ["-l", "DEBUG", "app.log"]],
    "csv_sum": [["sales.csv"]],
    "tree": [["src"]],
    "replace": [["cat", "fox", "notes.txt"], ["zebra", "x", "a.txt"], []],
    "top_words": [["a.txt"], ["-n", "3", "notes.txt"], ["--version"],
                  ["-help"]],
}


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


def const_value(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Mult, ast.Sub)):
        left = const_value(node.left)
        right = const_value(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Mult):
            return left * right
        return left - right
    if isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.USub, ast.UAdd)):
        value = const_value(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        items = [const_value(elt) for elt in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(items)
        if isinstance(node, ast.Set):
            return set(items)
        return items
    if isinstance(node, ast.Dict):
        return {const_value(k): const_value(v)
                for k, v in zip(node.keys, node.values)}
    raise ValueError("non-constant fixture node: %r" % (node,))


text = read("test/cli_harness.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]
tree_ast = ast.parse(text)
assigns = {}
for node in tree_ast.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name):
        # FIXTURE uses "x" * 200 repetition, which literal_eval
        # rejects; walk name/call-free constant trees directly.
        if not any(isinstance(n, (ast.Name, ast.Call, ast.Attribute))
                   for n in ast.walk(node.value)):
            assigns[node.targets[0].id] = const_value(node.value)

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""AI-style CLI programs, run for real '
                      'against stock.'
      and "once under stock 4.14.1 and" in text
      and "stdout, stderr, the exit code and the whole" in text)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import filecmp", "import os", "import shutil",
          "import subprocess", "import sys"])
check("HERE and WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work", "cli")' in code)
check("FIXTURE dict exact", assigns.get("FIXTURE") == FIXTURE)
check("RUNS dict exact", assigns.get("RUNS") == RUNS)
check("test/cli programs equal RUNS keys",
      sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, "test", "cli"))
             if f.endswith(".ml")) == sorted(RUNS))
check("sandbox wipes then writes fixture exact",
      "shutil.rmtree(path, ignore_errors=True)" in code
      and "for name, text in FIXTURE.items():" in code
      and 'open(p, "w").write(text)' in code)
check("tree reads every file as bytes by relpath exact",
      "for root, _, files in os.walk(path):" in code
      and "out[os.path.relpath(p, path)] = "
          'open(p, "rb").read()' in code)
check("build via compile.sh, failure counts and continues",
      'build = subprocess.run([os.path.join(HERE, "compile.sh"), '
      'src, "-o", binary],' in code
      and "if build.returncode != 0:" in code
      and "failed += 1" in code and "continue" in code
      and "{build.stdout[-800:]}{build.stderr[-800:]}" in text)
check("stock reference is ocamlc check=True exact",
      'subprocess.run(["ocamlc", "-o", refbin, src], check=True,' in code)
check("fresh sandbox per side, cwd, timeout 30 exact",
      'for label, exe in (("ref", refbin), ("got", binary)):' in code
      and "sandbox(box)" in code
      and "r = subprocess.run([exe] + args, cwd=box, "
          "capture_output=True," in code
      and "timeout=30)" in code)
check("compared tuple is stdout/stderr/exit/tree, PROG-normalised",
      'results.append((r.stdout.replace(exe.encode(), b"PROG"),' in code
      and 'r.stderr.replace(exe.encode(), b"PROG"),' in code
      and "r.returncode, tree(box)))" in code
      and "if results[0] != results[1]:" in code)
check("mismatch diffs four labelled parts exact",
      'for what, a, b in zip(("stdout", "stderr", "exit", "tree"),' in code
      and 'print(f"  {name} {args}: differs")' in code)
check("roster count gate exact",
      assigns.get("EXPECTED_PROGRAMS") == 6
      and assigns.get("EXPECTED_RUNS") == 14
      and "total_runs = sum(len(v) for v in RUNS.values())" in code
      and "if len(RUNS) != EXPECTED_PROGRAMS or "
          "total_runs != EXPECTED_RUNS:" in code
      and 'print(f"cli: FAIL roster {len(RUNS)} programs/'
          '{total_runs} runs, "' in code)
check("summary and exit shape exact",
      'print(f"cli: {len(programs)} programs, {runs} runs against '
      'stock, "' in code
      and "return 1 if failed else 0" in code
      and 'if __name__ == "__main__":' in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/cli_harness_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/cli_harness_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
