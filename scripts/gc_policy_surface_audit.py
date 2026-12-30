#!/usr/bin/env python3
"""Audit: test/gc_policy.py's GC numeric-contract gate is claimed.

test/gc_policy.py probes the incremental collector's numeric
contract in ten probes: parameters, compaction, reclaim,
minor-tree death, space_overhead pacing, max_overhead brake,
the 32MB tier loop, catchable Out_of_memory, catchable
Stack_overflow, and cycle-end finaliser/weak/alarm order.
No surface audit referenced the file; only a thin claim audit
mentioned it.
Red probe 2026-12-31: the summary printed len(notes) and the
exit code looked only at fails, with no pinned total, so
deleting any probe (say the oom/stack catchable limits) still
exited 0 reporting fewer probes noted -- the contract surface
could vanish section by section while the gate stayed green.
Fixed in the same change: EXPECTED_PROBES=10 checked before
the summary, a short count appending a loud failure.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- EXPECTED_PROBES exact and the empty-gate guard exact;
- probe order exact (8 probe calls plus pacing/brake manual);
- parameter values exact (minor 262144, increment 15,
  space_overhead 120, max_overhead 500, stack_limit 1048576,
  allocation_policy 2, clamps);
- compaction/reclaim/minor-tree anchors and thresholds exact;
- pacing and brake argument sets and verdicts exact;
- tier32 trigger numbers exact;
- oom/stack catchable shapes and capped-heap env exact;
- cycle-end env and finaliser/weak/alarm verdicts exact;
- build/run shape and summary/exit exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/gc_policy_surface_audit.py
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


text = read("test/gc_policy.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

probes = [n.args[0].value for n in ast.walk(ast.parse(text))
          if isinstance(n, ast.Call)
          and getattr(n.func, "id", "") == "probe"]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The numeric contract of the incremental collector, probed.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os, subprocess, sys",
          "from pathlib import Path"])
check("expected total exact",
      "EXPECTED_PROBES = 10" in code)
check("empty-gate guard exact",
      "if len(notes) != EXPECTED_PROBES:" in code
      and 'fails.append(f"probe total {len(notes)} != {EXPECTED_PROBES}")'
      in code)
check("probe order exact",
      probes == ["params", "compact", "reclaim", "minor_tree",
                 "tier32", "oom", "stack", "cycle_end"]
      and text.index('build("pacing"') < text.index('build("brake"')
      < text.index('probe("tier32"'))
check("parameter values exact",
      all(s in text for s in (
          "c.Gc.minor_heap_size = 262144",
          "c.Gc.major_heap_increment = 15",
          "c.Gc.space_overhead = 120",
          "c.Gc.max_overhead = 500",
          "c.Gc.stack_limit = 1048576",
          "c.Gc.allocation_policy = 2",
          'check "so-clamped" (c.Gc.space_overhead = 1)',
          'check "policy-kept-2" (c.Gc.allocation_policy = 2)')))
check("compaction anchors exact",
      all(s in text for s in (
          'check "shrank" (s.Gc.heap_words < before.Gc.heap_words * 3 / 4)',
          'check "rss-dropped" (rss1 < rss0 - 8192)',
          'check "live+free=heap"',
          'check "stat-no-collect"',
          'check "quick-zeros"',
          'check "step" (d > 0 && d <= max (was / 4) 200000)')))
check("reclaim and minor-tree exact",
      all(s in text for s in (
          "while (Gc.quick_stat ()).Gc.major_collections < start + 2 && !n < 400 do",
          'check "slices" (!n < 100)',
          'check "reused" (heap2 <= heap1 + heap1 / 5)',
          'check "tree-died-young" (promoted < minor / 4)')))
check("pacing verdict exact",
      'tight = run(exe, args=("12",)); loose = run(exe, args=("400",))'
      in code
      and "if not (t[0] > l[0] and t[2] == l[2] == 4000):" in code)
check("brake argument set and verdicts exact",
      'for mo in ("1000", "0", "50", "1000000"):' in code
      and 'if res["0"][0] == 0: fails.append' in text
      and 'if res["1000000"][0] != 0: fails.append' in text
      and 'if res["50"][0] == 0: fails.append' in text)
check("tier32 trigger exact",
      all(s in text for s in (
          "Gc.space_overhead = 12; Gc.max_overhead = 1000;",
          "if heap > !baseline + !baseline / 16 + 262144 then begin",
          'check "triggered" (!compactions >= 2)',
          'check "heap-tight" (s.Gc.heap_words < 4_000_000)')))
check("oom catchable shape and env exact",
      all(s in text for s in (
          "Bytes.create 50_000_000",
          "Array.make 10_000_000 0",
          "Bytes.create (-1)",
          'env={"OCAML_SA_GC_HEAP_KB": "2048", "OCAML_SA_GC_MAX_KB": "4096"}')))
check("stack catchable shape exact",
      all(s in text for s in (
          "deep 10_000_000",
          "alloc_deep 10_000_000",
          "with Stack_overflow -> \"trampoline\"",
          'then print_endline "FAIL stack"')))
check("cycle-end env and verdicts exact",
      all(s in text for s in (
          'env={"OCAML_SA_GC_SLICE_WORDS": "1024", "OCAML_SA_GC_NURSERY_KB": "64"}',
          'print_endline "FAIL weak key kept"',
          'print_endline "FAIL finaliser"',
          'print_endline "FAIL alarm per slice"')))
check("build and run shape exact",
      'r = subprocess.run([str(HERE/"compile.sh"), str(p), "-o", str(WORK/name)],'
      in code
      and "timeout=300" in text
      and 'if r.returncode != 0 or "FAIL" in r.stdout:' in code)
check("summary and exit exact",
      'print(f"gc policy: {len(notes)} probes noted, {len(fails)} failures")'
      in code
      and "sys.exit(1 if fails else 0)" in code)
check("README scripts index lists this audit",
      "scripts/gc_policy_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/gc_policy_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
