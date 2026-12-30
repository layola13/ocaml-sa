#!/usr/bin/env python3
"""Audit: test/scanf_matrix.py's Scanf gate is claimed.

test/scanf_matrix.py generates one program covering integer,
float and text spellings through every Scanf conversion,
width and range shape, counters/suppression, %S/%C over every
byte, and 1423 float bit patterns scanned back through four
spellings, requiring byte-identical output against stock
4.14.1 in one process.  No audit referenced the file beyond
listing it.
Red probe 2026-12-31: cases/nchunks/nbits were all derived
with no pinned total, and stock and ours run the same
generated program, so trimming INT_STRINGS 54 -> 10 dropped
2866 spelling cases to 1414, stock still ran rc=0 with fewer
lines, and the gate would have stayed byte identical and
green -- the conversion surface could vanish section by
section.  Fixed in the same change: EXPECTED_CASES/CHUNKS
checked before any build, EXPECTED_BITS checked on the
stock reading.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- the three expected totals exact and both guards exact;
- spelling lists exact by their boundary anchors and counts
  (54 integer, 40 float, 11 text);
- integer/float/text format families exact in order, with
  their case increments;
- counters, two-scan, %S/%C byte sweep sections exact by
  anchors and increments;
- bit-pattern generation exact (11 specials, every 23rd
  exponent, four fractions both signs, LCG 700, four
  scan-back spellings);
- chunk assembly exact (12-body chunks, all run in order);
- build/run shape: compile.sh, stock ocamlc, both run with
  timeout 1800, byte comparison and summary exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/scanf_matrix_surface_audit.py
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


text = read("test/scanf_matrix.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

lists = {}
for node in ast.walk(ast.parse(text)):
    if (isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", "").endswith("_STRINGS")):
        lists[node.targets[0].id] = len(node.value.elts)

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Scanf matrix against stock 4.14.1, byte for byte.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import subprocess", "import sys"])
check("expected totals exact",
      all(s in code for s in (
          "EXPECTED_CASES = 2866",
          "EXPECTED_CHUNKS = 6",
          "EXPECTED_BITS = 1423")))
check("empty-gate guards exact",
      "if (cases, nchunks) != (EXPECTED_CASES, EXPECTED_CHUNKS):" in code
      and 'print("FAIL scanf-matrix case total %d/%d != %d/%d"' in code
      and "if nbits != EXPECTED_BITS:" in code
      and 'print("FAIL scanf-matrix bit total %d != %d"' in code)
check("spelling list counts exact",
      lists == {"INT_STRINGS": 54, "FLOAT_STRINGS": 40,
                "TEXT_STRINGS": 11})
check("spelling boundary anchors exact",
      all(s in text for s in (
          '"4611686018427387903"', '"-4611686018427387904"',
          '"18446744073709551616"', '"deadbeefcafe"',
          '"1" * 64', '"42junk"', '"0xg"',
          '"5e-324"', '"0x1.fffffffffffffp1023"', '"1.5e3x"',
          '"]x["', '"a" * 40')))
check("integer format family exact",
      '("%d", "string_of_int"), ("%i", "string_of_int"),' in code
      and '("%nd", "Nativeint.to_string"), ("%ni", "Nativeint.to_string"),'
      in code
      and '("%0d", "string_of_int"), ("%_d%n", "string_of_int")]:' in code
      and "cases += len(INT_STRINGS)" in code)
check("float format family exact",
      'for fmt in ["%f", "%e", "%E", "%g", "%G", "%F", "%h", "%H",' in code
      and '"%3f", "%8f", "%.0f", "%.2f", "%.6f", "%10.3f", "%0f"]:' in code
      and "cases += len(FLOAT_STRINGS)" in code
      and "(fun x -> Int64.to_string (Int64.bits_of_float x))))) fstrs"
      in text)
check("text format family exact",
      'for fmt in ["%[0-9]", "%[a-z]", "%[^,;]", "%[]x[]", "%[a-]", "%[-a]",'
      in code
      and '"%s", "%3s", "%s@,", "%s@;", "%c", "%0c", "%B", "%b"]:' in code
      and "cases += len(TEXT_STRINGS)" in code)
check("counters and two-scan sections exact",
      '"counters [" ^ s ^ "] "' in text
      and 'ss s "%s%n%l%N"' in text
      and '"two [" ^ s ^ "] "' in text
      and 'Scanf.bscanf ib "%3s"' in text
      and "cases += 2 * (len(INT_STRINGS) + len(TEXT_STRINGS))" in code)
check("byte sweep section exact",
      "for i = 0 to 255 do" in text
      and "String.init 256 Char.chr; String.make 3000 'a']" in text
      and "cases += 256 + 8" in code)
check("bit generation exact",
      "for e = 0 to 2046 do" in text
      and "if e mod 23 = 0 then" in text
      and "[0L; 1L; 0xfffffffffffffL; 0x123456789abcdL]" in text
      and "6364136223846793005L" in text
      and "for _ = 1 to 700 do" in text
      and 'print_endline ("bit patterns: " ^ string_of_int (List.length bits));'
      in text)
check("four scan-back spellings exact",
      all(s in text for s in (
          'back (Printf.sprintf "%.17g" x)',
          'back (Printf.sprintf "%h" x)',
          'back (Printf.sprintf "%F" x)',
          'back (Printf.sprintf "%.6e" x)')))
check("chunk assembly exact",
      "chunks = [body[i:i + 12] for i in range(0, len(body), 12)]" in code
      and 'return "\\n".join(out) + "\\n", cases, len(chunks)' in code)
check("build and run shape exact",
      '[os.path.join(HERE, "compile.sh"), src, "-o", '
      'os.path.join(WORK, "matrix")],' in code
      and 'subprocess.run(["ocamlc", "-o", '
      'os.path.join(WORK, "matrix.ref"), src],' in code
      and text.count("timeout=1800") == 2
      and "if got.stdout == ref.stdout and got.returncode == 0:" in code)
check("summary and exit exact",
      'print(f"scanf matrix: {len(ref.stdout)} bytes identical to stock "'
      in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/scanf_matrix_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/scanf_matrix_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
