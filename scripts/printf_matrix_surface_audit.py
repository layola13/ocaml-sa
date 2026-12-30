#!/usr/bin/env python3
"""Audit: test/printf_matrix.py's format gate is claimed.

test/printf_matrix.py generates one program covering every
Printf conversion against its flags, widths and precisions
over boundary values, plus the float conversions over 7700
bit patterns x 27 sweep formats, and requires byte-identical
output against stock 4.14.1 in one process.  No audit
referenced the file beyond listing it.
Red probe 2026-12-31: cases/nfmts/nchunks/nbits were all
derived with no pinned total, and stock and ours run the
same generated program, so shrinking the generator (integer
conversions diuxXo cut to d) dropped 6774 cases to 3454 and
stayed byte identical and green -- the conversion surface
could vanish section by section.  Fixed in the same change:
EXPECTED_CASES/SWEEP_FORMATS/CHUNKS checked before any
build, EXPECTED_BITS checked on the stock reading.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- the four expected totals exact and both guards exact;
- integer conversion/flag/precision loops exact, sized
  l/L/n value lists exact;
- float conversion/flag/precision loops exact;
- star width/precision and string/char/bool sections exact
  by their anchors and case increments;
- sweep format list exact in order, bit-pattern generation
  exact (every seventh exponent, eight fractions, LCG 3000);
- one-process chunk assembly exact (80-line boundary chunks,
  one chunk per sweep format, all runs every chunk);
- build/run shape: compile.sh, stock ocamlc, both run all
  with timeout 1800, byte comparison and summary exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/printf_matrix_surface_audit.py
"""
import ast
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


text = read("test/printf_matrix.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

sweep = []
for node in ast.walk(ast.parse(text)):
    if (isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", "") == "sweep_fmts"):
        sweep = [elt.value for elt in node.value.elts]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Printf format matrix against stock '
      '4.14.1, byte for byte.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import subprocess", "import sys"])
check("expected totals exact",
      all(s in code for s in (
          "EXPECTED_CASES = 6774",
          "EXPECTED_SWEEP_FORMATS = 27",
          "EXPECTED_CHUNKS = 33",
          "EXPECTED_BITS = 7700")))
check("empty-gate guards exact",
      "if (cases, nfmts, nchunks) != (EXPECTED_CASES," in code
      and 'print("FAIL printf-matrix case total %d/%d/%d != %d/%d/%d"'
      in code
      and "if nbits != EXPECTED_BITS:" in code
      and 'print("FAIL printf-matrix bit total %d != %d"' in code)
check("integer matrix loops exact",
      text.count('for conv in "diuxXo":') == 2
      and 'for flags in ["", "-", "+", " ", "#", "0", "-#", '
      '"+0", "#0", "+#"]:' in code
      and 'for prec in ["0", "1", "3", "10", "20"]:' in code
      and "cases += 16" in code)
check("sized value lists exact",
      all(s in text for s in (
          "Int32.max_int; Int32.min_int",
          "Int64.max_int; Int64.min_int",
          "Nativeint.max_int; Nativeint.min_int",
          'for shape in ["", "#", "+", "0", "20", "-20", ".10", '
          '"#.10", "020"]:')))
check("float matrix loops exact",
      'for conv in "feEgGFhH":' in code
      and 'for flags in ["", "-", "+", " ", "#", "0", "+#", "+0"]:'
      in code
      and 'for prec in ["0", "1", "6", "12", "17", "20"]:' in code
      and "cases += 23" in code)
check("star and string sections exact",
      "[%*.*f|%*d|%.*d|%*s|%.*h]" in text
      and "[100; 324; 1074]" in text
      and "cases += 12" in code
      and "[%s|%8s|%-8s|%S|%12S|%-12S]" in text
      and "%C|%5C|%-5C|" in text
      and "%B|%8B|%-8B|" in text
      and "cases += 18" in code)
check("sweep formats exact in order",
      sweep == ["%.6f", "%.0f", "%.2f", "%.20f", "%.6e", "%.0e",
                "%.17e", "%.6g", "%.0g", "%.1g", "%.12g", "%.17g",
                "%.3g", "%+.2f", "%.6E", "%.6G", "%F", "%.3F", "%h",
                "%.0h", "%.1h", "%.3h", "%.12h", "%.13h", "%.20h",
                "%H", "%#F"])
check("bit generation exact",
      "for e = 0 to 2046 do" in text
      and "if e mod 7 = 0 then" in text
      and "6364136223846793005L" in text
      and "for _ = 1 to 3000 do" in text)
check("one-process chunk assembly exact",
      "chunks = [boundary[i:i+80] for i in range(0, len(boundary), 80)]"
      in code
      and "chunks += [[f] for f in sweep[1:]]" in code
      and "return \"\\n\".join(lines) + \"\\n\", cases, "
      "len(sweep_fmts), len(chunks)" in code)
check("build and run shape exact",
      '[os.path.join(HERE, "compile.sh"), src, "-o", '
      'os.path.join(WORK, "matrix")],' in code
      and 'subprocess.run(["ocamlc", "-o", '
      'os.path.join(WORK, "matrix.ref"), src],' in code
      and text.count("timeout=1800") == 2
      and "if got.stdout == ref.stdout and got.returncode == 0:"
      in code)
check("summary and exit exact",
      'print(f"printf matrix: {len(ref.stdout)} bytes identical to stock "'
      in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/printf_matrix_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/printf_matrix_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
