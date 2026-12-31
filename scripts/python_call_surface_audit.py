#!/usr/bin/env python3
"""Audit: the Python dangerous-call surface stays exactly known.

The tracked Python call surface was unpinned (found 2026-12-28):
an AST census of the 152 tracked .py files shows no bare
dynamic-evaluation, dynamic-import, or interactive-input call,
no shell-out through the os module's system/popen/spawn family,
exactly one compile() call (script_surface, which compiles
tracked scripts to check they parse and never runs them),
exactly one shell=True subprocess call (the separate-linking
test's fixed ocamldep sort command), network imports only in
the release script (two urllib import lines), no socket or
serialization-loader imports anywhere, exactly one os.execv
(the printexc pty probe re-execing itself), and dynamic module
loading through importlib in exactly six harnesses.
unsafe_surface pins the OCaml side of this; the Python side
was unpinned, so one casual dynamic-evaluation call, shell
string, or network import slipped into a script or test would
quietly widen the supply surface of a fresh clone and surface
only at review -- later still behind the memory gate.

The census is AST-based, so spellings inside strings, comments,
and this audit's own tables are not calls and the audit can
include itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 732, tracked .py census at least
  153 (index paths, so an untracked scratch file cannot pad
  or trip the counts);
- bare dynamic-evaluation / dynamic-import / input calls and
  the os system/popen/spawn family appear in no tracked .py;
- compile() is exactly the known one in script_surface;
- shell=True is exactly the known one in the separate-linking
  test;
- urllib imports are exactly the release script's two lines,
  and socket/pickle/marshal/ftplib/smtplib/telnetlib/http/
  requests imports appear nowhere;
- os.execv is exactly the known one in the printexc probe;
- importlib exec_module loading is exactly the known six
  harnesses, once each;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/python_call_surface_audit.py
"""
import ast
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
ZERO_BARE = {"eval", "exec", "__import__", "input"}
ZERO_OS_PREFIX = ("os.system", "os.popen", "os.spawn")
COMPILE_EXPECTED = {"scripts/script_surface_audit.py": 1}
SHELL_TRUE_EXPECTED = {"test/seplink.py": 1}
URLLIB_EXPECTED = {"scripts/github_release.py": 2}
ZERO_IMPORTS = {"socket", "pickle", "marshal", "ftplib",
                "smtplib", "telnetlib", "http", "requests"}
EXECV_EXPECTED = {"test/printexc_notty/run.py": 1}
EXEC_MODULE_EXPECTED = {
    "scripts/stdlib_sweep_surface_audit.py": 1,
    "test/chunk_identity.py": 1,
    "test/comdat_guard.py": 1,
    "test/compile_perf.py": 1,
    "test/dep_order.py": 1,
    "test/seplink.py": 1,
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 732", len(tracked) >= 732,
      "%d tracked" % len(tracked))
py_files = [p for p in tracked if p.endswith(".py")]
check("tracked .py census at least 153", len(py_files) >= 153,
      "%d py" % len(py_files))


def dotted(fn):
    parts = []
    node = fn
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


zero_hits = collections.Counter()
compile_hits = collections.Counter()
shell_true_hits = collections.Counter()
urllib_hits = collections.Counter()
zero_import_hits = collections.Counter()
execv_hits = collections.Counter()
exec_module_hits = collections.Counter()
for path in py_files:
    try:
        tree = ast.parse(read_text(path))
    except (SyntaxError, UnicodeDecodeError, OSError) as exc:
        zero_hits[path + " unparseable: " + str(exc)] += 1
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top == "urllib":
                    urllib_hits[path] += 1
                if top in ZERO_IMPORTS:
                    zero_import_hits[path + " " + top] += 1
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if top == "urllib":
                urllib_hits[path] += 1
            if top in ZERO_IMPORTS:
                zero_import_hits[path + " " + top] += 1
        elif isinstance(node, ast.Call):
            name = dotted(node.func)
            if name in ZERO_BARE or (name and
                                     name.startswith(ZERO_OS_PREFIX)):
                zero_hits[path + " " + name] += 1
            if name == "compile":
                compile_hits[path] += 1
            if name == "os.execv":
                execv_hits[path] += 1
            if name and name.endswith(".exec_module"):
                exec_module_hits[path] += 1
            for kw in node.keywords:
                if (kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True):
                    shell_true_hits[path] += 1

check("no dynamic-evaluation/import/input or os shell-out calls",
      not zero_hits, str(dict(zero_hits)))
check("compile() is exactly the known one in script_surface",
      dict(compile_hits) == COMPILE_EXPECTED, str(dict(compile_hits)))
check("shell=True is exactly the known one in seplink",
      dict(shell_true_hits) == SHELL_TRUE_EXPECTED,
      str(dict(shell_true_hits)))
check("urllib imports are exactly the release script's two",
      dict(urllib_hits) == URLLIB_EXPECTED, str(dict(urllib_hits)))
check("no socket/serialization/network imports anywhere",
      not zero_import_hits, str(dict(zero_import_hits)))
check("os.execv is exactly the known one in the printexc probe",
      dict(execv_hits) == EXECV_EXPECTED, str(dict(execv_hits)))
check("exec_module loading is exactly the known six harnesses",
      dict(exec_module_hits) == EXEC_MODULE_EXPECTED,
      str(dict(exec_module_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/python_call_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/python_call_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
