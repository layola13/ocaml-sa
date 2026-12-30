#!/usr/bin/env python3
"""Audit: test/dce_scale.py's disappearance claim is claimed.

test/dce_scale.py is the manual DCE scale readings script
(gate_coverage pins it manual on purpose).  Its header says it
"fails only when a program gives the wrong answer or a shape
that should disappear does not" -- but until 2026-12-31 measure
never parsed the dce stats line counts, and the one shape run
without build returned True unconditionally, so a dead chain or
pure data list that stopped disappearing would still read rc0.
Red probe 2026-12-31: replacing the stock differential
comparison with True left gate_coverage, scripts_catalog,
ci_audit_wiring and workflow_surface all green.

The fix parses the stats line and asserts per shape: vanish
(dead chain, pure list) must shrink under a tenth or under the
stdlib-floor ceiling, stay (live chain, used and unused concat
-- concatenation is an effect) must keep over half.  Thresholds
calibrated on the RESULT readings: 160,607 -> 5,037 and
336,512 -> 4,639 vanish; 160,624 -> 116,520 and
373,434 -> 280,657 stay.

Pinned, 2026-12-31:
- header claim, manual marker and shapes exact;
- stats regex, vanish ceiling and shrink_ok branches exact,
  unknown expect is False, never a silent pass;
- measure verdict wiring: missing stats line fails, wrong
  shape fails, build path returns ok and verdict, no-build
  path returns verdict (not True);
- stock differential comparison exact;
- main roster exact: five shapes, vanish/stay assignment,
  defaults 3000/8000, any non-True exits 1;
- shape count gate exact: EXPECTED_SHAPES = 5 pinned with
  roster comment, len(results) mismatch prints FAIL and
  exits 1 before the any-non-True gate (red probe
  2026-12-31: deleting the concat-unused shape left four
  measures, py_compile green, and the runtime any() gate
  would exit 0 on four True results);
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dce_scale_surface_audit.py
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


text = read("test/dce_scale.py")
lines = text.splitlines()
slines = [l.strip() for l in lines]

check("shebang and disappearance claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and "This is a readings script, not a gate: it prints times and line"
          in text
      and "counts and fails only when a program gives the wrong answer or a"
          in text
      and "shape that should disappear does not." in text)
check("stats regex exact",
      'STATS_RE = re.compile(r"dce\\[[a-z]+\\]: (\\d+) -> (\\d+) lines,")'
          in slines)
check("vanish ceiling exact",
      "VANISH_CEILING = 12000" in slines
      and "# chain went 160,607 -> 5,037 lines and the pure list 336,512 ->"
          in text
      and "# 4,639, while the live chain and the used concat kept over 70%."
          in text)
check("shrink_ok branches exact",
      "def shrink_ok(expect, before, after):" in slines
      and 'if expect == "vanish":' in slines
      and "return after * 10 < before or (after < before and after < VANISH_CEILING)"
          in slines
      and 'if expect == "stay":' in slines
      and "return after * 2 > before" in slines
      and slines.count("return False") == 1)
check("measure signature exact",
      "def measure(name, source, build=False, expect=None):" in slines
      and 'run([COMPILER, "--no-dce", path, "-o",' in text
      and 'run([COMPILER, "--dce-stats", path, "-o",' in text)
check("verdict wiring exact",
      "verdict = True" in slines
      and "if expect is not None:" in slines
      and "m = STATS_RE.search(stats)" in slines
      and 'line += f"; NO STATS LINE for expect={expect}"' in slines
      and "elif not shrink_ok(expect, int(m.group(1)), int(m.group(2))):"
          in slines
      and 'line += f"; SHAPE DID NOT {expect.upper()}"' in slines
      and slines.count("verdict = False") == 2)
check("stock differential exact",
      "ok = out.stdout == ref.stdout and out.returncode == ref.returncode"
          in slines
      and "'matches stock' if ok else 'WRONG ANSWER'" in text)
check("return paths exact",
      "return ok and verdict" in slines
      and "return verdict" in slines
      and "return True" not in slines)
check("shape generators exact",
      "def chain(n, live):" in slines
      and "def catalog(n, mode):" in slines
      and 'body = (f"{i:06d}" * 20)[:100]' in slines
      and "String.concat" in text)
check("main roster exact",
      re.findall(r'expect="(\w+)"', text)
          == ["vanish", "stay", "vanish", "stay", "stay"]
      and 'n = int(os.environ.get("DCE_SCALE_N", "3000"))' in slines
      and 'd = int(os.environ.get("DCE_SCALE_DATA", "8000"))' in slines
      and "if any(r is not True for r in results):" in slines
      and "sys.exit(1)" in slines)
check("shape count gate exact",
      "EXPECTED_SHAPES = 5" in slines
      and "# Five shapes: dead chain vanish, live chain stay, data list"
          in text
      and "if len(results) != EXPECTED_SHAPES:" in slines
      and 'print(f"dce-scale: FAIL {len(results)} shapes, "' in slines
      and 'f"expected {EXPECTED_SHAPES}")' in slines
      and slines.index("if len(results) != EXPECTED_SHAPES:")
          < slines.index("if any(r is not True for r in results):"))
check("line count exact", len(lines) == 168)
check("README scripts index lists this audit",
      "scripts/dce_scale_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/dce_scale_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
