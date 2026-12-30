#!/usr/bin/env python3
"""Audit: test/seplink.py's separate-linking contract is claimed.

test/seplink.py is the gate that the object boundary is
invisible: slots, exception identifiers and DCE are decided
before the cut, exactly one object holds the heap and _start,
cached objects are reused whole, fine chunks and segmented
init cross boundaries, the asm/object/ELF guards refuse a
private heap or stub by name, and direct-.o mode switches
rebuild or hit the backend cache as claimed.  No audit
referenced it.  Red probe 2026-12-31: deleting the
one_heap_one_start check left the file compiling and no audit
mentioned it -- a second heap could come back and nothing
would say so, and the summary only reported derived
passed/failed with no total pinned.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths, passed/failed state, EXPECTED_TOTAL 48
  with the case-total gate before the summary;
- check and compare call-site name order exactly;
- compare() equality on stdout, stderr and return code;
- separate project manifest/runtime/one-heap/cache anchors;
- fine-chunks, no-DCE and uncaught anchors;
- the 9 test/projects roster and the project loop;
- segmented pair anchors (48 units, segments in runtime);
- asm guard anchors (heap helper, text bounds, missing
  builtin, stub removed whole);
- object/prelude guard labels and string-data anchor;
- ELF guard labels, good object and not-ELF anchor;
- direct-.o anchors (mode, no chunk text, switch back
  rebuilds, switch again hits backend cache);
- summary line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/seplink_surface_audit.py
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


text = read("test/seplink.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Separate linking, tested where an '
                      'object boundary could show.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import importlib.util", "import json", "import os",
          "import shutil", "import subprocess", "import sys"])
check("HERE WORK and state exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work_seplink")'
      in code
      and "passed, failed = 0, []" in code)
check("EXPECTED_TOTAL 48 and case-total gate exact",
      "EXPECTED_TOTAL = 48" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code
      and "% (passed + len(failed), EXPECTED_TOTAL))" in code)
check("check call sites exact",
      re.findall(r'\bcheck\("([a-z_]+)"', text)
      == ["manifest_units", "runtime_is_one_object",
          "one_heap_one_start", "cache_reuses_objects",
          "separate_project", "fine_chunks_actually_cut",
          "fine_chunks", "no_dce", "uncaught_across_objects",
          "project_", "guard_heap_helper", "guard_heap_helper",
          "guard_text_bounds", "guard_text_bounds",
          "guard_missing_builtin", "guard_missing_builtin",
          "stub_removed_whole", "guard_object_",
          "guard_object_", "guard_object_string_data",
          "guard_prelude_bounds", "guard_prelude_bounds",
          "guard_prelude_missing", "guard_prelude_missing",
          "guard_elf_good", "guard_elf_", "guard_elf_",
          "guard_elf_not_elf", "guard_elf_not_elf",
          "direct_o_mode", "direct_o_no_chunk_text",
          "direct_o_switch_back_rebuilds",
          "direct_o_switch_again_hits_backend_cache",
          "direct_o_project"])
check("compare call sites exact",
      re.findall(r'\bcompare\("([a-z_]+)"', text)
      == ["separate_project", "cached_build_runs", "fine_chunks",
          "no_dce", "uncaught_across_objects", "project_",
          "direct_o_project", "direct_o_switch_back_runs",
          "direct_o_switch_again_runs"])
check("compare equality exact",
      "ok = (a.stdout, a.stderr, a.returncode) == "
      "(b.stdout, b.stderr, b.returncode)" in text)
check("separate project anchors exact",
      'all(u in names for u in ("runtime", "State", "Make", '
      '"Work",' in text
      and 'sum(1 for c in man["chunks"] if c["runtime"]) == 1'
      in text
      and 'check("one_heap_one_start", holders == want, '
          '"(%s)" % holders)' in text
      and 'all(c["cached"] for c in man2["chunks"])' in text)
check("fine no-dce uncaught anchors exact",
      '"OCAML_SA_UNIT_LINES": "2500"' in text
      and "len(parts) > 5" in text
      and '{"OCAML_SA_NO_DCE": "1"}' in text
      and 'raise (Lost "overboard")' in text)
check("projects roster exact",
      sorted(os.listdir(os.path.join(ROOT, "test", "projects")))
      == ["cyclic", "diamond", "direct_calls", "functors",
          "interfaces", "labels", "lazy", "scanf_config",
          "variants"]
      and "for name in sorted(os.listdir(projects)):" in text)
check("segmented anchors exact",
      "for i in range(48):" in text
      and 'check(label + "_segments_in_runtime",' in text
      and "len(segs) == 1 and segs[0][\"runtime\"]" in text)
check("asm guard anchors exact",
      "su.finish_asm(chunk, unit_s, [])" in text
      and '["sa_nosuch_builtin"]' in text
      and 'removed == ["ocaml_init_X_1"]' in text)
check("object and prelude guard anchors exact",
      'for label, data in (("start",' in text
      and '("heap_equ", b".equ SA_HEAP_BYTES, 1\\n")' in text
      and "su.check_object_asm(\"X\", b'    .ascii "
          "\"_start: stub\"\\n')" in text
      and "su.check_prelude_asm(" in text)
check("elf guard anchors exact",
      'su.check_object_elf("X", good, ["x"], ["ocaml_alloc"])'
      in text
      and '("missing_func",' in text
      and '("unknown_section",' in text
      and 'su.check_object_elf("X", b"not an object", ["x"], [])'
      in text)
check("direct-o anchors exact",
      'man.get("asm_mode") == "object+direct-o" and fb == []'
      in text
      and '{"OCAML_SA_DIRECT_O": "0"}' in text
      and 'bb["hits"] == bb["files"]' in text
      and 'bb["misses"] == 0' in text)
check("summary and exit exact",
      'print("\\n%d passed, %d failed%s" % (passed, len(failed),'
      in text
      and "return 1 if failed else 0" in code)
check("README scripts index lists this audit",
      "scripts/seplink_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/seplink_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
