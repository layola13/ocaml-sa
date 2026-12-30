#!/usr/bin/env python3
"""Audit: test/bundle_overlap.py's overlap shape is the claimed one.

test/bundle_overlap.py proves the bundle-as-a-job scheduler does
not move bytes: the overlapped build, the serial build
(OCAML_SA_NO_BUNDLE_OVERLAP=1), one job, four jobs and the pool
off all write the same .cmi bytes and the same SA; deleting only
the bundle's cache entry still takes the unit hits after the
bundle lands; a too-narrow first bundle retries under overlap
with serial-identical bytes; a type error in a gated unit fails
loudly instead of hanging a waiter; and the timing line proves
units really typed before the bundle landed, so a silent fall
back to serial cannot pass.  No audit referenced it beyond the
gitignore work-dir list.  Red probe 2026-12-31: weakening the
.cmi/SA byte equality to a non-None check, dropping the
typed-before-landing count requirement, and dropping the
leaf00 diagnostic requirement left gitignore, script_surface,
python_source_surface, gate_coverage and ci_audit_wiring all
green -- the harness could silently stop proving byte identity,
real overlap or the loud gated failure, and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring claim lines and import surface exactly;
- HERE/FRONTEND/WORK paths exactly, check/write/digest helpers;
- fixture shape: 14 leaves of 30 typing-heavy bindings, a
  Hashtbl diamond mid, and a main touching Format/Unix/Scanf;
- build_it runs project_cmi graph-only then the frontend with
  unit-cache/deps/digests/cmi-dir, timeout default 300, graph
  failure recorded, .cmi set and SA sha256 returned;
- overlap base at JOBS=2 with timing, timing line regex exact
  and typed-before-landing count strictly positive, base
  failure exits 1 early;
- serial/jobs1/jobs4/pool-off variants exactly, each compared
  byte-equal to the overlap base;
- bundle-entry deletion: exactly one bundle- entry, removed,
  warm rebuild byte-equal and the hits-taken line required;
- narrow-bundle retry: Stdlib.Queue fixture, too narrow in
  stderr, retry bytes match the serial build;
- gated type error: leaf00 rewritten ill-typed, build fails
  with leaf00 named, timeout 120 so a hang cannot pass;
- EXPECTED_TOTAL=12 pinned with the case-total gate before
  the summary (red probe: skipping the jobs4 variant at
  runtime, 12 to 11, left this audit green; the total gate
  now fails loud instead);
- final line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/bundle_overlap_surface_audit.py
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


text = read("test/bundle_overlap.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The bundle as a job: typing runs '
                      'around it, bytes do not move.'
      and "the same .cmi bytes and the same SA" in text
      and "a silent fall back to serial cannot pass" in text
      and "fails loudly instead of hanging a waiter" in text)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import hashlib", "import os", "import re",
          "import shutil", "import subprocess", "import sys"])
check("HERE, FRONTEND and WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'FRONTEND = os.path.join(HERE, "_build", "default", '
          '"bin", "main.exe")' in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_bundle_overlap")' in code
      and "passed, failed = 0, []" in code)
check("check/write/digest helpers exact",
      "def check(name, ok, detail=\"\"):" in code
      and "def write(path, text):" in code
      and "def digest(path):" in code
      and "return hashlib.sha256(f.read()).hexdigest()" in code)
check("fixture shape exact: 14 leaves, diamond, vendored main",
      "shutil.rmtree(WORK, ignore_errors=True)" in code
      and "LEAVES = 14" in code
      and "% (i, j, j + 2, i) for j in range(30))" in code
      and '"let tbl = Hashtbl.create 16\\n"' in code
      and "Format.asprintf" in text
      and "Unix.gettimeofday" in text
      and "Scanf.sscanf" in text)
check("build_it graph then frontend exact",
      "def build_it(label, env, cold=True, timeout=300):" in code
      and '[sys.executable, os.path.join(HERE, "scripts", '
          '"project_cmi.py"),' in code
      and 'proj, "--build", build, "--graph-only",' in code
      and 'check(label + " graph", False, r.stderr[-300:])'
          in code
      and '[FRONTEND, "--unit-cache", '
          'os.path.join(build, ".unit-cache"),' in code
      and 'capture_output=True, text=True, env=e, cwd=HERE, '
          'timeout=timeout)' in code)
check("build_it returns cmi set and SA digest exact",
      'cmis = {f: digest(os.path.join(build, f))' in code
      and 'for f in sorted(os.listdir(build)) '
          'if f.endswith(".cmi")}' in code
      and "return (cmis, digest(out)), r.stderr" in code
      and "return None, r.stderr" in code)
check("overlap base at jobs 2 with timing exact",
      'base, err = build_it("overlap", {"OCAML_SA_JOBS": "2", '
      '"OCAML_SA_TIMING": "1"})' in code
      and 'check("overlap build", base is not None, '
          'err[-300:] if base is None else "")' in code)
check("timing line proves real overlap exact",
      'm = re.search(r"bundle overlap: child ([\\d.]+)s wall '
      'holding one of 2 slots, "' in code
      and 'r"(\\d+) units typed before it landed, '
          '(\\d+) waited", err)' in code
      and 'check("units typed before the bundle landed",' in code
      and "bool(m) and int(m.group(2)) > 0," in code)
check("base failure exits 1 early exact",
      "if base is None:" in code
      and 'print("bundle-overlap: %d passed, %d failed" '
          '% (passed, len(failed)))' in code
      and text.count("sys.exit(1)") == 1)
check("serial/jobs1/jobs4/pool-off variants exact",
      '("serial", {"OCAML_SA_JOBS": "2", '
      '"OCAML_SA_NO_BUNDLE_OVERLAP": "1"}),' in code
      and '("jobs1", {"OCAML_SA_JOBS": "1"}),' in code
      and '("jobs4", {"OCAML_SA_JOBS": "4"}),' in code
      and '("pool-off", {"OCAML_SA_JOBS": "2", '
      '"OCAML_SA_NO_WORKER_POOL": "1"})]:' in code)
check("every variant byte-equal to overlap base exact",
      "got, err = build_it(label, env)" in code
      and 'check(label + " .cmi and SA bytes", got == base,'
          in code)
check("exactly one bundle entry deleted exact",
      'cache = os.path.join(build, ".unit-cache")' in code
      and 'bundles = [f for f in os.listdir(cache) '
          'if f.startswith("bundle-")]' in code
      and 'check("one bundle entry to delete", '
          'len(bundles) == 1, ",".join(bundles))' in code
      and "os.remove(os.path.join(cache, f))" in code)
check("bundle miss warm rebuild byte-equal, hits taken exact",
      'got, err = build_it("bundle-miss-unit-hits",' in code
      and '{"OCAML_SA_JOBS": "2", "OCAML_SA_TIMING": "1"}, '
          'cold=False)' in code
      and 'check("bundle miss with unit hits: same bytes", '
          'got == base,' in code
      and 'check("the hits were taken, not recompiled",' in code
      and 'bool(re.search(r"bundle miss, \\d+ cache hits, '
          '0 compiled", err)),' in code)
check("narrow bundle fixture and retry exact",
      '"let q = Stdlib.Queue.create ()\\n"' in code
      and 'got, err = build_it("narrow-overlap", '
          '{"OCAML_SA_JOBS": "2",' in code
      and 'check("narrow bundle retries under overlap",' in code
      and 'got is not None and "too narrow" in err, '
          'err[-300:])' in code)
check("narrow retry bytes match serial exact",
      'serial, _ = build_it("narrow-serial", '
          '{"OCAML_SA_JOBS": "2",' in code
      and 'check("narrow retry bytes match serial", '
          'got == serial)' in code
      and "proj, build = saved" in code)
check("gated type error fails loudly exact",
      'write(os.path.join(proj, "leaf00.ml"),' in code
      and '"let total : string = 3\\nlet name = \\"x\\"\\n")'
          in code
      and 'got, err = build_it("type-error", '
          '{"OCAML_SA_JOBS": "2"}, timeout=120)' in code
      and 'check("gated type error fails loudly",' in code
      and 'got is None and "leaf00" in err, err[-300:])' in code)
check("expected total and case-total gate exact",
      "EXPECTED_TOTAL = 12" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code
      and "% (passed + len(failed), EXPECTED_TOTAL))" in code
      and text.count('check("') == 8)
check("final line and exit shape exact",
      code[-2] == 'print("bundle-overlap: %d passed, %d failed" '
                  '% (passed, len(failed)))'
      and code[-1] == "sys.exit(1 if failed else 0)"
      and text.count("check(") == 11)
check("README scripts index lists this audit",
      "scripts/bundle_overlap_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/bundle_overlap_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
