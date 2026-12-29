#!/usr/bin/env python3
"""Audit: no interactive-debug residue in the tracked tree.

The tracked tree's debug surface was unpinned (found 2026-12-28):
of 729 tracked files, the interactive-debug spellings (the
three-letter Python debug modules, the builtin stop call, the
trace-setting call and the JS console call) appear nowhere at all,
the upstream runtime comment word appears exactly once in
stdlib/marshal.ml and, since 2026-12-29, in the known
counts in README.md and the ocamldebug absence audit that
pins that surface, and Python assert statements (AST census, so
strings and comments do not count) total exactly thirteen across
four known files, with no debug-module import anywhere.  debt_marker
pins debt words, but a debugging session's residue was unpinned:
a stop call or debug-module import left in a script or harness hangs
CI or a reader on an interactive prompt, and assert statements
quietly spreading into gate code vanish wholesale under -O --
each surfacing only at a real run, later still behind the memory
gate.

The spellings are assembled from fragments below so this audit's
own text carries none of them and the census can include the
audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 730, tracked .py census at least 151
  (index paths, so an untracked scratch file cannot pad or trip
  the counts);
- the interactive-debug spellings appear in no tracked
  UTF-8-decodable file;
- the upstream runtime comment word appears in exactly the
  known files and counts (stdlib/marshal.ml once, plus the
  README index entry and absence audit added 2026-12-29);
- Python assert statements are exactly the known thirteen,
  per file, and no .py imports a debug module;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/debug_surface_audit.py
"""
import ast
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
ZERO = ["p" + "db", "ip" + "db", "pu" + "db",
        "break" + "point", "set" + "_trace",
        "console" + "." + "log"]
ZERO_PAT = re.compile(r"\b(%s)\b" % "|".join(
    re.escape(s) for s in ZERO))
COMMENT_WORD = "debug" + "ger"
COMMENT_PAT = re.compile(r"\b%s\b" % COMMENT_WORD)
COMMENT_EXPECTED = {
    "README.md": 3,
    "scripts/ocaml_debugger_surface_audit.py": 13,
    "stdlib/marshal.ml": 1,
}
ASSERT_EXPECTED = {
    "patches/catalog-raw-194.py": 6,
    "scripts/push_inc.py": 4,
    "test/chunk_identity.py": 2,
    "test/shape_projection.py": 1,
}
DEBUGGER_MODULES = {"p" + "db", "ip" + "db", "pu" + "db"}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 730", len(tracked) >= 730,
      "%d tracked" % len(tracked))
py_files = [p for p in tracked if p.endswith(".py")]
check("tracked .py census at least 151", len(py_files) >= 151,
      "%d py" % len(py_files))

zero_hits = {}
comment_hits = {}
for path in tracked:
    try:
        text = read_bytes(path).decode("utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    n = len(ZERO_PAT.findall(text))
    if n:
        zero_hits[path] = n
    n = len(COMMENT_PAT.findall(text))
    if n:
        comment_hits[path] = n
check("interactive-debug spellings appear nowhere",
      zero_hits == {}, str(zero_hits))
check("upstream runtime comment word in exactly the known file",
      comment_hits == COMMENT_EXPECTED, str(comment_hits))

asserts = {}
debug_imports = []
for path in py_files:
    tree = ast.parse(read_bytes(path).decode("utf-8"))
    n = sum(isinstance(node, ast.Assert)
            for node in ast.walk(tree))
    if n:
        asserts[path] = n
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        if any(name.split(".")[0] in DEBUGGER_MODULES
               for name in names):
            debug_imports.append(path)
check("Python assert statements are exactly the known thirteen",
      asserts == ASSERT_EXPECTED, str(asserts))
check("no tracked .py imports a debug module",
      debug_imports == [], str(debug_imports))

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/debug_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/debug_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
