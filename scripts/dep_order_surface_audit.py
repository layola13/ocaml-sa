#!/usr/bin/env python3
"""Audit: test/dep_order.py's link-order gate is claimed.

test/dep_order.py is the gate for scripts/project_cmi.py's
ocamldep_order reproducing stock ocamldep -sort sweep for sweep
(the leftover reversal between sweeps is the part a textbook
topological sort would get wrong): 4 named cases pin the reversal,
interface waiting, cycles behind interfaces and self reference,
then 120 seeded random graphs argue with stock at length.  No
audit referenced the file beyond listing it.
Red probe 2026-12-31: shrinking the random sweep from range(120)
to range(0) still exited 0 with only the 4 named cases counted --
nothing pinned the case total, so the random surface could vanish
and the gate stayed green.  Fixed in the same change:
EXPECTED_TOTAL = 124 and a total mismatch appends a failure.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- project_cmi loaded from scripts/ by path, temp work dir;
- EXPECTED_TOTAL exact (the empty-gate guard) and its check;
- check(): stock -sort and -modules both run per case, mod_deps
  parsed from -modules, got compared to want exactly, stock
  failure means want is None;
- the 4 named cases present, in order;
- random sweep shape: seed, 120 trials, cycles from trial 80,
  1-12 modules shuffled, ml/mli probabilities, dep probability
  and the List/Nope/Stdlib outsiders, capitalised stems, input
  order shuffled on odd trials;
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dep_order_surface_audit.py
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


text = read("test/dep_order.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""ocamldep_order against stock ocamldep -sort.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import importlib.util", "import os", "import random",
          "import shutil", "import subprocess", "import sys",
          "import tempfile"])
check("project_cmi loaded by path exact",
      '"project_cmi", os.path.join(HERE, "scripts", "project_cmi.py"))'
      in code
      and "spec.loader.exec_module(pc)" in code
      and 'WORK = tempfile.mkdtemp(prefix="dep-order-")' in code)
check("expected total exact",
      "EXPECTED_TOTAL = 124" in code)
check("empty-gate guard exact",
      "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("check runs stock both ways exact",
      's = subprocess.run(["ocamldep", "-sort"] + rel, cwd=d,' in code
      and 'm = subprocess.run(["ocamldep", "-modules"] + rel, cwd=d,'
      in code
      and "mod_deps[k.strip()] = v.split()" in code
      and "got = pc.ocamldep_order(rel, mod_deps)" in code
      and "want = None if s.returncode else s.stdout.split()" in code
      and "if got == want:" in code)
check("named cases exact in order",
      [l for l in code if l.startswith('check("')]
      == ['check("sweep reversal",',
          'check("a body waits for both files",',
          'check("cycle behind interfaces",',
          'check("self reference",',
          'check("random %d%s" % (trial, " (cycles allowed)" '
          'if cyclic else ""),'])
check("random sweep shape exact",
      "rng = random.Random(20261219)" in code
      and "for trial in range(120):" in code
      and "cyclic = trial >= 80" in code
      and 'mods = ["M%d" % i for i in range(rng.randint(1, 12))]'
      in code
      and "rng.shuffle(mods)" in code)
check("random file shape exact",
      'for kind, has in (("ml", rng.random() < 0.9),' in code
      and '("mli", rng.random() < 0.4)):' in code
      and "deps = [x for x in pool if rng.random() < 0.3]" in code
      and 'deps.append(rng.choice(["List", "Nope", "Stdlib"]))' in code
      and "stem = mod if rng.random() < 0.3 else mod.lower()" in code)
check("random input order exact",
      'rel = ["./" + f for f in sorted(files)]' in code
      and "if trial % 2:" in code
      and "rng.shuffle(rel)" in code
      and 'check("random %d%s" % (trial, " (cycles allowed)" '
          'if cyclic else ""),' in code)
check("summary and exit exact",
      'print("dep_order: %d passed, %d failed" % (passed, '
      'len(failed)))' in code
      and "sys.exit(1 if failed else 0)" in code)
check("README scripts index lists this audit",
      "scripts/dep_order_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/dep_order_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
