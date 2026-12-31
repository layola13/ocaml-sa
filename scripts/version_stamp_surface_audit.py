#!/usr/bin/env python3
"""Audit: the version stamp's note section and pin parsing are exact.

scripts/version_stamp.py spells the one line every linked binary
carries in its alloc .note.ocaml_sa section -- frontend version,
backend pin, heap arena size -- so a shipped artifact answers
"what built you" after strip.  version_pin only pinned that it
reads VERSION and spells no version copy.  Red probe 2026-12-31:
namesz 9 to 8, NT_VERSION 1 to 2, the pin regex (.+) to (.*),
heap default 256 to 64 and dropping the alloc flag "a" from the
section line all at once left version_pin, scripts_catalog
1155/1155 and python_source_surface 15/15 green.  A drifted
namesz or type corrupts the note readelf parses, a loosened pin
regex stamps an empty pin, and a wrong heap default mislabels
the .bss arena on every artifact built without SA_HEAP_MB.

Pinned, 2026-12-31:
- shebang and the docstring's load-bearing claims (alloc note
  section, readelf/strings discovery, VERSION as the frontend
  number, pin read off the resolved backend path, 256 default);
- frontend_version: reads VERSION under --here, strips, empty
  or unreadable falls back to unknown, never raises;
- backend_pin: abspath split, reversed scan, ocaml-sci-(.+)$
  anchored, basename-or-unknown fallback;
- stamp_string: SA_HEAP_MB or 256, the exact one-line format,
  and the heap guard -- digits only, 4..8192, loud exit naming
  the value, normalized spelling (an unguarded stamp carried
  abc/3/8193 and quote-bearing values into the .asciz rc0);
- note_asm: desc is stamp plus NUL, section line with alloc
  flag and @note, align 4 three times, namesz 9, descsz from
  len(desc), NT_VERSION 1, asciz name and stamp in order;
- main: --here and --backend both required, --emit-asm switch,
  stamp line newline-terminated, exit through sys.exit(main());
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/version_stamp_surface_audit.py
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


def code_lines(text):
    return [l.strip() for l in text.splitlines()
            if l.strip() and not l.strip().startswith("#")]


src = read("scripts/version_stamp.py")
lines = src.splitlines()
code = code_lines(src)

check("version_stamp shebang exact",
      lines[0] == "#!/usr/bin/env python3")
check("docstring claims alloc note and discovery path",
      "alloc .note.ocaml_sa section" in src
      and "readelf -n prog" in src
      and "strings prog | grep ocaml-sa" in src
      and "nothing at runtime reads it" in src)
check("docstring claims VERSION source and pin-from-path",
      "The frontend version is the VERSION file" in src
      and "ocaml-sci-<pin>" in src
      and "stamps its own" in src
      and "or its 256 default" in src)
check("imports exact, no extras",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import argparse", "import os", "import re",
          "import sys"])
check("frontend_version reads VERSION, strips, unknown fallback",
      'with open(os.path.join(here, "VERSION")) as f:' in code
      and 'return f.read().strip() or "unknown"' in code
      and "except OSError:" in code
      and code.count('return "unknown"') == 1)
check("backend_pin reversed scan and anchored regex exact",
      "parts = os.path.abspath(backend).split(os.sep)" in code
      and "for part in reversed(parts):" in code
      and 'm = re.match(r"ocaml-sci-(.+)$", part)' in code
      and "return m.group(1)" in code
      and src.count("ocaml-sci-(") == 1)
check("backend_pin basename-or-unknown fallback exact",
      'return os.path.basename(backend) or "unknown"' in code)
check("stamp_string heap default and one-line format exact",
      'heap_mb = os.environ.get("SA_HEAP_MB") or "256"' in code
      and 'return "ocaml-sa %s backend=%s heap_mb=%s" % (' in code
      and "str(int(heap_mb)))" in code
      and src.count('"256"') == 1
      and src.count("SA_HEAP_MB") == 4)
check("stamp_string heap guard digits, range, loud exit exact",
      'if not re.fullmatch(r"[0-9]+", heap_mb) \\' in code
      and "or not 4 <= int(heap_mb) <= 8192:" in code
      and 'sys.exit("version_stamp: SA_HEAP_MB %r is not a heap "' in code
      and code.index('if not re.fullmatch(r"[0-9]+", heap_mb) \\')
      < code.index('return "ocaml-sa %s backend=%s heap_mb=%s" % ('))
check("note_asm desc is stamp plus NUL",
      'desc = stamp.encode() + b"\\0"' in code)
check("note_asm section line alloc flag and @note exact",
      "'\\t.section .note.ocaml_sa,\"a\",@note\\n'" in code
      and src.count(".note.ocaml_sa") == 2)
check("note_asm header longs exact: namesz 9, descsz, type 1",
      src.count('"\\t.long 9\\n"') == 1
      and src.count('"\\t.long %d\\n"') == 1
      and src.count('"\\t.long 1\\n"') == 1
      and "% (len(desc), stamp))" in src)
check("note_asm align 4 three times, asciz name then stamp",
      src.count('"\\t.align 4\\n"') == 3
      and src.count('\'\\t.asciz "ocaml-sa"\\n\'') == 1
      and src.count('\'\\t.asciz "%s"\\n\'') == 1
      and src.index('\'\\t.asciz "ocaml-sa"\\n\'')
      < src.index('\'\\t.asciz "%s"\\n\''))
check("main arguments required, emit-asm switch exact",
      'ap.add_argument("--here", required=True)' in code
      and 'ap.add_argument("--backend", required=True)' in code
      and 'ap.add_argument("--emit-asm", action="store_true",' in code
      and "stamp = stamp_string(a.here, a.backend)" in code)
check("main output shape and exit exact",
      'sys.stdout.write(note_asm(stamp) if a.emit_asm '
      'else stamp + "\\n")' in code
      and code[-2:] == ['if __name__ == "__main__":',
                        "sys.exit(main())"])
check("README scripts index lists this audit",
      "scripts/version_stamp_surface_audit.py"
      in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/version_stamp_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
