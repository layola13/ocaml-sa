#!/usr/bin/env python3
"""Audit: the splitter's identity, guards and argument shape are exact.

scripts/split_units.py is the separate-linking entry compile.sh
drives: it partitions the whole-program .sa, stamps every chunk
identity, checks what the backend hands back in object and
direct-.o modes, and links.  separate_knob pinned the budget
defaults and the DIRECT_O default, fn_limit_linker pinned the
linker choice order and the lld thread default.  Red probe
2026-12-31: dropping sa_heap from OBJECT_HEAP_SYMBOLS, raising
the jobs cap min(4,...) to min(64,...), reverting
CHUNK_IDENTITY to ocaml-sa-chunk-1, adding .init_array to
OBJECT_SECTIONS, truncating backend_identity to path+size and
widening sa_env_items from SA_ to OCAML_SA_ all left
scripts_catalog 1158/1158, separate_knob, fn_limit_linker and
python_source_surface green.  Each is a silent failure shape:
a heap symbol escaping into a unit object links a private heap,
a reverted chunk identity serves objects assembled under the
old placement, a truncated backend identity or a narrowed env
set serves objects built by another backend or setting, and a
raised jobs cap oversubscribes the machine the budget was
measured on.

Pinned, 2026-12-31:
- shebang, imports exact, version_stamp reached via sys.path;
- CHUNK_IDENTITY version string, IDENT/CALL_REF/AMP_REF regexes;
- die: stderr prefix and exit 1; env_count: a misspelled count
  knob dies naming the knob at exit 2, matching the frontend,
  and the jobs/budget range guards refuse negative jobs and
  sub-1 budgets whichever spelling supplied them;
- asm_mode conflict refusal (legacy-strip plus explicit
  DIRECT_O dies, never silently picks one);
- object guards: OBJECT_FORBIDDEN three shapes, OBJECT_SECTIONS
  exact set, text/rodata COMDAT section regexes,
  OBJECT_HEAP_SYMBOLS exact set, ELF header constants
  (64-bit LE, type 1, machine 62);
- backend_identity four-field format, sa_env_items SA_ prefix
  sorted, sa_env_digest sha256 of the JSON list;
- main: argument list exact, --backend/--chunks-only and
  --backend-cache-dir/--chunks-only refusals, jobs cap 4,
  .chunks/.units directory suffixes, stamp tail format and
  .build-stamp path, plain main() entry;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/split_units_surface_audit.py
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


src = read("scripts/split_units.py")
lines = src.splitlines()
code = code_lines(src)

check("split_units shebang exact",
      lines[0] == "#!/usr/bin/env python3")
check("imports exact, version_stamp via script dir",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import argparse", "import bisect", "import mmap",
          "import concurrent.futures", "import shutil",
          "import threading", "import hashlib", "import json",
          "import os", "import re", "import struct",
          "import subprocess", "import sys", "import time",
          "import version_stamp"]
      and "sys.path.insert(0, os.path.dirname("
          "os.path.abspath(__file__)))" in code)
check("chunk identity version exact, spelled once",
      'CHUNK_IDENTITY = b"ocaml-sa-chunk-2"' in code
      and src.count("ocaml-sa-chunk-") == 1)
check("ident and reference regexes exact",
      'IDENT = r"[A-Za-z_][A-Za-z0-9_]*"' in code
      and 'CALL_REF = re.compile(r"\\bcall @(%s)" % IDENT)' in code
      and 'AMP_REF = re.compile(r"&(%s)" % IDENT)' in code)
check("die is stderr prefix plus exit 1",
      'sys.stderr.write("ocaml-sa: separate: %s\\n" % msg)' in code
      and code.count("sys.exit(1)") == 1)
check("asm_mode conflict dies, never silently picks",
      'if direct and "OCAML_SA_DIRECT_O" in os.environ:' in code
      and 'die("OCAML_SA_LEGACY_STRIP and OCAML_SA_DIRECT_O are "'
          in code
      and 'return "legacy-strip"' in code
      and 'return "object+direct-o" if direct else "object"'
          in code)
check("object forbidden shapes exact: _start, stub, heap equ",
      'rb"(?m)^(_start:|# ocaml-sci stub for extern |'
      '\\.equ SA_HEAP_BYTES)")' in code)
check("object sections exact set, no extras",
      'OBJECT_SECTIONS = {".text", ".rodata", ".data", '
      '".data.rel.ro",' in code
      and '".bss", ".note.GNU-stack"}' in code
      and src.count("OBJECT_SECTIONS =") == 1)
check("comdat section regexes exact",
      'r"^\\.text\\.(sa_f_|sa_pr_|sa_ep_|sa_pk_)'
      '[A-Za-z0-9_.$-]+$")' in code
      and 'OBJECT_RODATA_SECTION = re.compile('
          'r"^\\.rodata\\.(sa_k_[0-9a-f]{32})$")' in code)
check("object heap symbols exact set",
      'OBJECT_HEAP_SYMBOLS = {"_start", "sa_heap", '
      '"SA_HEAP_BYTES",' in code
      and '"sa_modstate_tab"}' in code
      and src.count("OBJECT_HEAP_SYMBOLS =") == 1)
check("elf header constants exact: 64-bit LE relocatable x86-64",
      'if len(data) < 64 or data[:4] != b"\\x7fELF" \\' in code
      and "or data[4] != 2 or data[5] != 1:" in code
      and "(e_type, e_machine) = struct.unpack_from("
          '"<HH", data, 16)' in code
      and "if e_type != 1 or e_machine != 62:" in code)
check("backend identity four fields exact",
      'return "%s:%d:%d:%d:%d" % (path, st.st_dev, st.st_ino,'
      in code
      and "st.st_size, st.st_mtime_ns)" in code)
check("sa env items SA_ prefix sorted, digest sha256 json",
      'if k.startswith("SA_"))' in code
      and "return sorted((k, v) for k, v in os.environ.items()"
      in code
      and "return hashlib.sha256(" in code
      and "json.dumps(sa_env_items()).encode()).hexdigest()"
      in code)
check("main argument list exact",
      [l for l in code if l.startswith("ap.add_argument")]
      == ['ap.add_argument("sa")',
          'ap.add_argument("--backend",',
          'ap.add_argument("--chunks-only", action="store_true",',
          'ap.add_argument("--out", required=True)',
          'ap.add_argument("--dir")',
          'ap.add_argument("--backend-cache-dir",',
          'ap.add_argument("--jobs", type=int,',
          'ap.add_argument("--budget-lines", type=int,',
          'ap.add_argument("--budget-funcs", type=int,',
          'ap.add_argument("--stats", action="store_true",'])
check("main mode refusals exact",
      "if not a.chunks_only and not a.backend:" in code
      and 'ap.error("--backend is required unless '
          '--chunks-only")' in code
      and "if a.chunks_only and a.backend_cache_dir:" in code)
check("count knobs loud: env_count names knob, exit 2",
      'default=env_count("OCAML_SA_JOBS", 0) or None' in src
      and 'default=env_count("OCAML_SA_UNIT_LINES", 60000)' in src
      and 'default=env_count("OCAML_SA_UNIT_FUNCS", 800)' in src
      and '"ocaml-sa: separate: %s is not a count: %r\\n"' in src
      and code.count("sys.exit(2)") == 1)
check("jobs/budget range guards exact",
      "if a.jobs is not None and a.jobs < 0:" in src
      and '"--jobs / OCAML_SA_JOBS must not be negative, "' in src
      and "if a.budget_lines < 1:" in src
      and '"--budget-lines / OCAML_SA_UNIT_LINES must be "' in src
      and "if a.budget_funcs < 1:" in src
      and '"--budget-funcs / OCAML_SA_UNIT_FUNCS must be "' in src)
check("jobs cap 4 and directory suffixes exact",
      "jobs = a.jobs or min(4, os.cpu_count() or 1)" in code
      and 'directory = a.dir or (a.out + (".chunks" if a.chunks_only'
      in code
      and 'else ".units"))' in code)
check("stamp tail format and build-stamp path exact",
      'stamp_tail = ("%s %d %d constprop=%s saenv=%s ld=%s '
      'mode=%s "' in code
      and '"stamp=%s") % (' in code
      and 'stamp_path = os.path.join(directory, ".build-stamp")'
      in code
      and ").hexdigest()[:16]" in code)
check("entry is plain main() call",
      code[-2:] == ['if __name__ == "__main__":', "main()"])
check("README scripts index lists this audit",
      "scripts/split_units_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/split_units_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
