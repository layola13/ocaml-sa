#!/usr/bin/env python3
"""Audit: test/run_gc.py's GC stress contract is claimed.

test/run_gc.py is the GC stress gate against stock 4.14.1:
programs in test/gc/ allocate far more than a capped 1 MiB
poisoned heap, must match stock byte-for-byte and exit code,
and must actually collect (colls > 0 from the collector's own
verbose line, so a pass that never collected cannot pass).
It also pins GC-off correctness, loud refusal of a bad env
value, capped-growth OOM readings, old corpus cases
collecting on every allocation, fd finalisation of unclosed
channels, and page return with a real RSS fall against the
return-off control.  No audit referenced the file.
Red probe 2026-12-31: weakening colls > 0 to >= 0, the fd
bar n < 20 to n < 9999, and the returned-pages bar
sum(vals) > 16 MiB to > 0 left scripts_catalog,
ci_audit_wiring, gate_coverage and python_source_surface
all green -- the gate could stop proving collection,
finalisation and page return and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and SMALL env (1 MiB cap, poison, verbose);
- per-program env overrides growth/recursion/pages exact;
- OLD corpus list exact (15 cases);
- gc roster pinned EXPECTED_GC (13 programs) and compared
  before the differential loop, so deleting a test/gc program
  turns the gate red instead of shrinking it (red probe
  2026-12-31: 3/13 programs and 0/15 old cases still exited 0
  in shape, no EXPECTED or old floor existed);
- missing old corpus binaries fail loudly naming them, not
  silently skipped;
- differential loop: stock ref, compile.sh build, stdout and
  exit equality, colls > 0 counted from verbose lines;
- GC-off churn identical with no collections;
- bad env value refuses exit 2 naming the variable;
- capped growth OOM exit 2 with live-words readings;
- old corpus rerun OCAML_SA_GC_EVERY=1 plus poison, stdout
  equals .ref and exit 0;
- fd finalise: 60 unclosed opens, fds < 20 after full_major;
- page return: sum > 16 MiB, free pages > 0, switch and
  poison return none, outputs identical, exits 0;
- RSS control: after_off - after > 4096 KiB, sentinels true
  in both runs;
- summary and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/run_gc_surface_audit.py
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


text = read("test/run_gc.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""GC stress against stock 4.14.1.')
check("import surface exact",
      [l for l in code if l.startswith("import ")]
      == ["import os, re, subprocess, sys"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work", "gc")'
      in code)
check("SMALL env exact",
      'SMALL = dict(OCAML_SA_GC_HEAP_KB="1024", '
      'OCAML_SA_GC_MAX_KB="1024",' in code
      and 'OCAML_SA_GC_POISON="1", OCAML_SA_GC_VERBOSE="1")'
      in code)
check("per-program env overrides exact",
      'ENVS = {"growth": dict(OCAML_SA_GC_HEAP_KB="512", '
      'OCAML_SA_GC_POISON="1",' in code
      and '"recursion": dict(OCAML_SA_GC_HEAP_KB="2048", '
      'OCAML_SA_GC_MAX_KB="2048",' in code
      and '"pages": dict(OCAML_SA_GC_HEAP_KB="8192", '
      'OCAML_SA_GC_VERBOSE="1")}' in code)
check("OLD corpus list exact",
      'OLD = ["28_partial_over", "29_tail_closures", '
      '"32_exn_basic", "33_exn_control",' in code
      and '"34_exn_builtin", "35_exn_patterns", '
      '"36_exn_order", "59_lazy_basic",' in code
      and '"60_lazy_exceptions", "61_lazy_patterns", '
      '"62_lazy_compare",' in code
      and '"26_closures", "63_functor_map", "66_recmodules", '
      '"76_hashtbl"]' in code)
check("gc roster pinned exact",
      'EXPECTED_GC = ["churn", "closures", "cycles", '
      '"cyclic_values",' in code
      and '"exceptions", "finalisers", "growth", "lazy_gc",'
      in code
      and '"pages", "recursion", "scanf_gc", "tables",'
      in code
      and '"weak_cache"]' in code
      and "if roster != EXPECTED_GC:" in code
      and 'fails.append(f"gc roster {roster} != expected '
          '{EXPECTED_GC}")' in code
      and "for n in roster:" in code)
check("missing old corpus fails loudly exact",
      "old_missing = []" in code
      and "old_missing.append(n)" in code
      and "if old_missing:" in code
      and 'fails.append(f"old corpus binaries missing, run '
          'the main gate "' in code)
check("differential loop exact",
      'ref = run(["ocaml", path])' in code
      and 'build = run([os.path.join(HERE, "compile.sh"), '
          'path, "-o", os.path.join(WORK, n)])' in code
      and "got = run([os.path.join(WORK, n)], "
          "ENVS.get(n, SMALL))" in code)
check("collections counted and required exact",
      'colls = got.stderr.decode().count("collect ") + '
      'got.stderr.decode().count(" gc: minor ")' in code
      and "if got.stdout == ref.stdout and got.returncode "
          "== ref.returncode and colls > 0:" in code)
check("gc-off churn exact",
      'dict(OCAML_SA_GC_OFF="1", OCAML_SA_GC_HEAP_KB="512", '
      'OCAML_SA_GC_VERBOSE="1"))' in code
      and 'if got.stdout == ref.stdout and b"collect " not '
          'in got.stderr and b" gc: minor " not in '
          'got.stderr:' in code)
check("bad env refused by name exact",
      'bad = run([os.path.join(WORK, "churn")], '
      'dict(OCAML_SA_GC_HEAP_KB="12x3"))' in code
      and 'if bad.returncode == 2 and '
          'b"OCAML_SA_GC_HEAP_KB" in bad.stderr:' in code)
check("capped growth OOM readings exact",
      'dict(OCAML_SA_GC_HEAP_KB="512", '
      'OCAML_SA_GC_MAX_KB="512"))' in code
      and 'if oom.returncode == 2 and b"live words after '
          'collecting" in oom.stderr:' in code)
check("old corpus every-allocation exact",
      'got = run([binp], dict(OCAML_SA_GC_EVERY="1", '
      'OCAML_SA_GC_POISON="1"))' in code
      and 'if got.stdout == open(refp, "rb").read() and '
          'got.returncode == 0:' in code)
check("fd finalise exact",
      "for _ = 1 to 60 do" in text
      and "Gc.full_major ();" in text
      and "n = int(got.stdout.decode().strip() or 999)"
      in code
      and "if got.returncode == 0 and n < 20:" in code)
check("page return bars exact",
      'rb"collect \\d+:.*returned bytes (\\d+)", g.stderr)]'
      in code
      and 'free = [int(x) for x in re.findall('
          'rb"free page bytes (\\d+)", g.stderr)]' in code
      and "if (sum(vals) > 16 * 1048576 and "
          "max(free, default=0) > 0" in code
      and "and not any(vals_off) and not any(vals_poi)"
      in code
      and "and g.stdout == g_off.stdout == g_poi.stdout"
      in code)
check("page return controls exact",
      'g_off, vals_off, _ = returned(dict('
      'OCAML_SA_GC_VERBOSE="1",' in code
      and 'OCAML_SA_GC_NO_RETURN="1"))' in code
      and 'OCAML_SA_GC_POISON="1"))' in code)
check("RSS fall against control exact",
      "Gc.max_overhead = 1000000" in text
      and "after_off = int(off[1])" in code
      and 'and parts[2] == "true" and off[2] == "true"'
      in code
      and "and after_off - after > 4096):" in code)
check("summary and exit shape exact",
      'print("gc stress FAILED:")' in code
      and "sys.exit(1)" in code
      and code[-1] == 'print("gc stress: " + '
                      '"; ".join(readings))')
check("README scripts index lists this audit",
      "scripts/run_gc_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/run_gc_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
