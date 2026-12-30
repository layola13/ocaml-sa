#!/usr/bin/env python3
"""Audit: test/prefix_scope.py's .cmi scope gate is claimed.

test/prefix_scope.py is the gate for the .cmi scope: one build,
one directory, nobody else's files -- the temp directory comes
back exactly as found, poisoned files at the old shared
/tmp/ocaml_sa_<unit> names are neither read nor touched,
concurrent builds sharing unit names each produce their own SA,
a kept scope's bytes do not depend on where it sits, and a lone
file with a sibling .mli fails the same way with or without a
stale .cmi planted at the old path.  No audit referenced the
file beyond listing it.
Red probe 2026-12-31: truncating the file after the poison
section still exited 0 with 5 passed -- nothing pinned the
check total, so the scope constraints could vanish section by
section and the gate stayed green.  Fixed in the same change:
EXPECTED_TOTAL = 13 and a total mismatch appends a failure.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- EXPECTED_TOTAL exact (the empty-gate guard) and its check;
- the 13 checks present, in order, names exact;
- build shape: TMPDIR pointed at the work tmpdir, the scope
  env popped unless explicitly kept, frontend invoked direct;
- poison shape: the four old shared names planted and digested;
- concurrency shape: 8 builds over 4 workers, both programs;
- kept-scope shape: two scopes of different path lengths,
  files/bytes/SA compared;
- sibling-.mli shape: real .cmi planted, failure required;
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/prefix_scope_surface_audit.py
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


text = read("test/prefix_scope.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The .cmi scope: one build, one '
      'directory, nobody else\'s files.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import concurrent.futures", "import hashlib",
          "import os", "import shutil", "import subprocess",
          "import sys"])
check("expected total exact",
      "EXPECTED_TOTAL = 13" in code)
check("empty-gate guard exact",
      "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("checks exact in order",
      [l.split('"')[1] for l in code
       if l.startswith('check("')]
      == ["build-a", "tmpdir-clean", "poison-build",
          "poison-untouched", "poison-sa-same", "concurrent",
          "concurrent-tmpdir", "scope-", "scope-files",
          "scope-bytes", "scope-sa", "sibling-mli-loud"])
check("build env shape exact",
      'env["TMPDIR"] = tmpdir' in code
      and 'env.pop("OCAML_SA_CMI_SCOPE", None)' in code
      and "return subprocess.run([FRONTEND, src, \"-o\", out],"
      in code)
check("poison names exact",
      'for name in ("ocaml_sa_list.cmi", "ocaml_sa_printf.cmi",'
      in code
      and '"ocaml_sa_ocaml_sa_input.cmi", '
      '"ocaml_sa_ocaml_sa_runtime.cmi"):' in code)
check("concurrency shape exact",
      "with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:"
      in code
      and "results = list(ex.map(one, range(8)))" in code)
check("kept scopes exact",
      'for name in ("s1", "scope-with-a-much-longer-name"):' in code
      and 'r = build(src_a, out, tmpdir, '
      '{"OCAML_SA_CMI_SCOPE": scope})' in code)
check("sibling mli plant exact",
      'shutil.copy(os.path.join(s1, "ocaml_sa_input.cmi"),' in code
      and 'os.path.join(tmpdir, "ocaml_sa_ocaml_sa_input.cmi"))'
      in code)
check("summary and exit exact",
      'print("%d passed; %d failed%s" % (passed, len(failed),'
      in code
      and "sys.exit(1 if failed else 0)" in code)
check("README scripts index lists this audit",
      "scripts/prefix_scope_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/prefix_scope_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
