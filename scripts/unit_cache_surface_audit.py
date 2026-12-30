#!/usr/bin/env python3
"""Audit: test/unit_cache.py's cache-honesty contract is claimed.

test/unit_cache.py is the gate for the unit cache's honesty:
a body edit recompiles only the edited unit, a table-moving
edit reaches exactly its consulters, an interface change
reaches downstream hidden behind an .mli, cached parallel
output is byte-identical to cacheless serial, torn cache
entries recompute byte-for-byte, and a worker type error
stays the official diagnostic.  No audit pinned those
assertions (ocaml_unit_surface only lists the file).
Red probe 2026-12-31: weakening the body-edit units check
to is-not-None, the cached==cacheless byte equality to
True, and the type-error diagnostic check to True left
scripts_catalog, ci_audit_wiring, gate_coverage and
python_source_surface all green -- the cache could start
lying about scope or bytes and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and the units-line regex exact;
- fixture modules (base/stream/side/main) exact;
- cold build compiles every unit (miss, 0, 4), output exact;
- cacheless serial (NO_CACHE, JOBS=1) .sa byte-identical;
- body edit recompiles one unit (hit, 3, 1), output exact;
- table edit and bounce flip reach consulters (>=2 compiled,
  >=1 hit), outputs exact, bounce flip back exact;
- interface change build and output exact;
- torn entries: every .unit halved or emptied, frontend
  cache dropped, recompute byte-identical to before;
- worker type error refuses with the official diagnostic;
- EXPECTED_TOTAL 18 pinned with its case-total gate (red
  probe 2026-12-31: deleting the cold/cacheless/interface
  build-rc checks, 18 to 15, left this audit green);
- summary line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/unit_cache_surface_audit.py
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


text = read("test/unit_cache.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The unit cache, tested for the ways '
                      'it can lie.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import re", "import shutil",
          "import subprocess", "import sys"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_unit_cache")' in code)
check("units-line regex exact",
      'm = re.search(r"units: bundle (\\w+), (\\d+) cache '
      'hits, (\\d+) compiled",' in code
      and "return (m.group(1), int(m.group(2)), "
          "int(m.group(3))) if m else None" in code)
check("fixture modules exact",
      '"val x : int\\nval f : int -> int\\n'
      'exception E of int\\n")' in code
      and '"let x = 40\\nlet f n = n + x\\n'
          'exception E of int\\n")' in code
      and 'write(os.path.join(proj, "stream.ml"), '
          '"let y = Base.f 2\\n")' in code
      and "'let s = String.concat \"-\" "
          "[\"a\"; \"b\"]\\n')" in code)
check("build goes through compile.sh --project exact",
      'return run([os.path.join(HERE, "compile.sh"), '
      '"--project", proj,' in code
      and 'env = {"OCAML_SA_TIMING": "1"}' in code)
check("cold compiles every unit exact",
      'check("cold compiles every unit", '
      'units_line(r.stderr) == ("miss", 0, 4),' in code
      and 'check("cold output", run([out]).stdout == '
          '"42 a-b 6\\ne7\\n")' in code)
check("cached parallel byte-identical to cacheless serial",
      'r = build({"OCAML_SA_NO_CACHE": "1", '
      '"OCAML_SA_JOBS": "1"})' in code
      and 'open(out + ".sa", "rb").read() == sa_cold)' in code)
check("body edit recompiles one unit exact",
      'units_line(r.stderr) == ("hit", 3, 1), '
      'str(units_line(r.stderr)))' in code
      and 'check("body edit output", run([out]).stdout == '
          '"43 a-b 6\\ne7\\n",' in code)
check("table edit reaches consulters exact",
      'check("table edit reaches its consulters",' in code
      and code.count("and units_line(r.stderr)[2] >= 2") == 2
      and code.count("and units_line(r.stderr)[1] >= 1,") == 2)
check("interface change exact",
      '"val x : int\\nval f : int -> int\\nval z : int\\n"'
      in code
      and 'write(os.path.join(proj, "stream.ml"), '
          '"let y = Base.f 2 + Base.z\\n")' in code
      and 'check("interface change output", '
          'run([out]).stdout == "43 a-b 6\\ne7\\n",' in code)
check("bounce flip exact",
      '"  a 100000\\n"' in code
      and 'check("bounce flip reaches its consulters",' in code
      and 'check("bounce flip back output",' in code)
check("torn cache recomputes byte-identical exact",
      'cache = os.path.join(proj, "_ocaml_sa_build", '
      '".unit-cache")' in code
      and 'fh.write(data[:len(data) // 2] if torn else b"")'
          in code
      and 'shutil.rmtree(os.path.join(proj, '
          '"_ocaml_sa_build", ".frontend-cache"),' in code
      and 'check("torn unit cache recomputes", '
          'r.returncode == 0 and torn > 0,' in code
      and 'open(out + ".sa", "rb").read() == '
          'sa_before_tear)' in code)
check("worker type error official diagnostic exact",
      'write(os.path.join(proj, "side.ml"), '
      '"let s = 1 + true\\n")' in code
      and 'check("worker type error refuses", '
          'r.returncode != 0' in code
      and 'and "has type bool" in r.stderr, '
          'r.stderr[-300:])' in code)
check("case total pinned exact",
      "EXPECTED_TOTAL = 18" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("summary and exit shape exact",
      'print("unit-cache: %d passed, %d failed" % '
      '(passed, len(failed)))' in code
      and "return 1 if failed else 0" in code
      and code[-1] == "sys.exit(main())")
check("README scripts index lists this audit",
      "scripts/unit_cache_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/unit_cache_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
