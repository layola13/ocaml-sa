#!/usr/bin/env python3
"""Audit: test/gc_pressure.py's pressure claim is claimed.

test/gc_pressure.py is the GC pressure harness: the same
programs collected far more often than any real run, dead
space poisoned, every mode calibrated on a probe before any
suite runs, and every program compared byte-for-byte against
stock 4.14.1.  No audit referenced the harness itself (only
its .ml fixtures).  Red probe 2026-12-31: dropping the
calibration collection floor to 0, loosening the slice
thresholds, and replacing the stock differential with True
left scripts_catalog, ci_audit_wiring, gate_coverage,
python_source_surface, gitignore, script_surface and
test_catalog all green -- the harness could stop collecting
and stop comparing and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- MODES table exact: nursery sizes, poison on every mode,
  minor-every rates, remembered/slice knobs, scales,
  verbose affordability, generational-only flags;
- SUITES, SKIP set and GC_LINE regex exact;
- argument defaults and --full shape exact;
- run() timeout shape (-99, TIMEOUT marker) exact;
- binary cache keyed by compiler plus compile.sh bytes,
  stale-binary rebuild rule exact;
- stock reference: threads via ocamlc -thread with
  unix/threads cma, plain via ocaml -w -a -alert -all,
  unix.cma only when Unix appears;
- generational probe and --require-generational refusal;
- unknown mode refusal, generational-only modes skipped
  loudly, never silently;
- calibration: collection floor 1000/20, probe output
  intact, failed calibration removes the mode;
- slice calibration thresholds exact (slices, median
  work, both phases, minors inside, cycles);
- suite case collection, SKIP and --only filtering, plus
  per-suite EXPECTED_SUITE_COUNTS pins (pressure 8, gc 13,
  corpus 122, threads 23 after SKIP; --only exempt) so a
  deleted program cannot shrink the gate silently;
- churn-stack scale-down only under every mode;
- verbose quiet for spawn/fork cases only;
- differential: stdout, exit code and stderr (GC lines
  stripped) all equal to stock;
- no runnable mode is a loud failure, failures exit 1,
  green summary shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/gc_pressure_surface_audit.py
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


text = read("test/gc_pressure.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""GC pressure: the same programs, '
                      'collected far more often than any')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import argparse, hashlib, os, re, subprocess, sys",
          "from concurrent.futures import ThreadPoolExecutor",
          "from pathlib import Path"])
check("MODES nursery and poison exact",
      '"tiny":       ({"OCAML_SA_GC_NURSERY_KB": "64", '
      '"OCAML_SA_GC_POISON": "1"}, 4, True, False),' in code
      and '"tiny16":     ({"OCAML_SA_GC_NURSERY_KB": "16", '
          '"OCAML_SA_GC_POISON": "1"}, 2, True, False),' in code)
check("MODES minor-every exact",
      '"every":      ({"OCAML_SA_GC_MINOR_EVERY": "1", '
      '"OCAML_SA_GC_POISON": "1"}, 1, False, False),' in code
      and '"every64":    ({"OCAML_SA_GC_MINOR_EVERY": "64", '
          '"OCAML_SA_GC_POISON": "1"}, 4, False, False),' in code)
check("MODES generational-only exact",
      '"OCAML_SA_GC_REMEMBERED_MAX": "16"}, 4, True, True),'
      in code
      and '"OCAML_SA_GC_SLICE_WORDS": "1024"}, 4, True, True),'
          in code)
check("SUITES SKIP GC_LINE exact",
      'SUITES = {"pressure": "test/gc_pressure", "gc": "test/gc",'
      in code
      and '"corpus": "test/corpus", "threads": "test/threads"}'
          in code
      and 'SKIP = {"threads/21_exit_semantics", '
          '"threads/13_socket_server"}' in code
      and 'GC_LINE = re.compile(rb"^ocaml-sa gc: '
          '(?:collect|minor|major|compact)\\b.*$", re.M)' in code)
check("argument defaults exact",
      'ap.add_argument("--mode", default="tiny")' in code
      and 'ap.add_argument("--suite", '
          'default="pressure,gc,threads")' in code
      and 'ap.add_argument("--timeout", type=int, default=300)'
          in code
      and 'ap.add_argument("--require-generational", '
          'action="store_true")' in code)
check("full shape exact",
      'A.mode, A.suite = "tiny,every,remembered,slice", '
      '"pressure,gc,corpus,threads"' in code)
check("run timeout shape exact",
      "except subprocess.TimeoutExpired as x:" in code
      and 'return subprocess.CompletedProcess(cmd, -99, '
          'x.stdout or b"", (x.stderr or b"") + b"\\nTIMEOUT")'
          in code)
check("cache key and stale rule exact",
      'key = hashlib.sha256(compiler.read_bytes() + '
      '(HERE / "compile.sh").read_bytes()).hexdigest()[:12]'
      in code
      and "if out.exists() and not A.rebuild and "
          "out.stat().st_mtime >= src.stat().st_mtime:" in code
      and 'sys.exit("build first: dune build")' in code)
check("stock reference exact",
      'r = run(["ocamlc", "-thread", "-o", str(exe), '
      '"unix.cma", "threads.cma", str(src)], timeout=180)'
      in code
      and 'cmd = ["ocaml", "-w", "-a", "-alert", "-all"] + '
          '(["unix.cma"] if "Unix" in text else []) + '
          '[str(src)] + args' in code)
check("generational probe exact",
      "GENERATIONAL = minor_colls > 0" in code
      and 'sys.exit("FAILED: --require-generational, but '
          'Gc.minor collected nothing")' in code)
check("unknown and skipped modes exact",
      'if m not in MODES: sys.exit(f"unknown mode {m} '
      '(have {\', \'.join(MODES)})")' in code
      and "if MODES[m][3] and not GENERATIONAL:" in code
      and "skipped_modes.append(m)" in code)
check("calibration floor exact",
      'every1 = env.get("OCAML_SA_GC_MINOR_EVERY") == "1"'
      in code
      and "want = 1000 if every1 else 20" in code
      and 'elif r.returncode == 0 and n >= want and '
          'r.stdout.startswith(b"probe keep-"):' in code)
check("failed calibration removes mode exact",
      code.count("modes.remove(m)") == 2
      and any("doing what the mode claims, so no suite result "
              "under it would mean anything" in l for l in code))
check("slice thresholds exact",
      'and len(slices) > 500 and med <= 2048 and '
      '{1, 2} <= phases' in code
      and "and inside > 100 and cycles >= 3):" in code
      and any('r2.stdout.startswith(b"probe 4000")' in l
              for l in code))
check("case collection exact",
      'for src in sorted((HERE / SUITES[suite]).glob("*.ml")):'
      in code
      and "if name in SKIP or (A.only and A.only not in name): "
          "continue" in code)
check("suite count gate exact",
      'EXPECTED_SUITE_COUNTS = {"pressure": 8, "gc": 13, '
      '"corpus": 122, "threads": 23}' in code
      and "if not A.only and len(mine) != "
          "EXPECTED_SUITE_COUNTS[suite]:" in code
      and any("without updating EXPECTED_SUITE_COUNTS" in l
              for l in code))
check("churn scale-down exact",
      'if name == "threads/19_churn_stack" and mode == "every":'
      in code
      and 'args = ["5000"]' in code)
check("verbose quiet spawn fork exact",
      'if verbose and name not in '
      '("threads/23_concurrent_spawn_stdio", '
      '"threads/24_fork_threads"):' in code
      and 'e["OCAML_SA_GC_VERBOSE"] = "1"' in code)
check("differential exact",
      "err = GC_LINE.sub(b\"\", got.stderr).strip()" in code
      and "if got.stdout == ref.stdout and got.returncode == "
          "ref.returncode and err == ref.stderr.strip():"
          in code)
check("no runnable mode loud exact",
      "if not modes:" in code
      and 'f"FAILED: no runnable mode (skipped '
          '{chr(44).join(skipped_modes)} as generational only); "'
          not in code
      and any("a green run that ran nothing is the failure "
              "this harness exists to prevent" in l for l in code))
check("failure and summary shape exact",
      'print(f"\\n{len(fails)} FAILED:")' in code
      and "sys.exit(1)" in code
      and 'print("gc pressure: green")' in code)
check("README scripts index lists this audit",
      "scripts/gc_pressure_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/gc_pressure_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
