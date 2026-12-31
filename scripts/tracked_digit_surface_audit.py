#!/usr/bin/env python3
"""Audit: digits in tracked paths stay in their known homes.

The tracked tree's digit surface was unpinned outside the
numbered suites (found 2026-12-28): of 1084 tracked files 371
paths carry a digit. Most are case numbers in the six numbered
suites (corpus/io/unix/threads/neg/uncaught), whose internal
numbering corpus_numbering already pins. Outside those suites
exactly 48 digit paths exist: five patches/ files naming their
ococ baseline, 29 scripts/ files (the joint lane contract
audits, dup2/f64/i32/i64/u64 spellings, wasm_mem_v2),
the wasm v2 probe workflow, test/io/inputs/utf8.txt, four
test/threads_smoke files and eight test/unix_probes files. No directory segment carries a
digit, and no basename outside the numbered suites starts with
one. Nothing pinned that whole surface: a versioned script, a
digit-bearing directory, or a stray numbered file outside the
suites would surface only at review or a real run -- behind the
memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084 and digit paths at
  least the current 371 (index entries, so an untracked
  scratch file cannot pad or trip the counts);
- numbered-suite digit homes at least their current counts
  (corpus 122, io 84, unix 38, uncaught 32, threads 25,
  neg 22), so a deleted case cannot shrink the surface
  silently while new cases may still land;
- digit paths outside the numbered suites are exactly the
  known 48, by home: patches 5, unix_probes 8,
  threads_smoke 4, scripts 29, workflows 1, io/inputs 1;
- no directory segment carries a digit, and no basename
  outside the numbered suites starts with a digit;
- digit kinds at least ml 293, json 32, py 30, out 4, sa 4,
  sh 2, patch 2, yml 1, txt 1, cmi 1, cmo 1, and no other kind
  carries a digit;
- every patches digit file names a three-digit ococ baseline;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_digit_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SUITE_HOMES = {"test/corpus": 122, "test/io": 84, "test/unix": 38,
               "test/uncaught": 32, "test/threads": 25,
               "test/neg": 22}
OUTSIDE = [".github/workflows/ococ-wasm-v2-probe.yml",
           "patches/catalog-raw-194.py",
           "patches/flatten-ococ192.sh",
           "patches/flatten-ococ194.sh",
           "patches/komodo192-v74.patch",
           "patches/komodo194-v75.patch",
           "scripts/dup2_fcntl_contract_audit.py",
           "scripts/f64_count_i64_count_joint_contract_audit.py",
           "scripts/f64_count_ptr_count_joint_contract_audit.py",
           "scripts/f64_count_u64_count_joint_contract_audit.py",
           "scripts/f64_u64_ptr_three_lane_joint_contract_audit.py",
           "scripts/i32_count_f64_count_joint_contract_audit.py",
           "scripts/i32_count_i64_count_joint_contract_audit.py",
           "scripts/i32_count_ptr_count_joint_contract_audit.py",
           "scripts/i32_count_return_joint_contract_audit.py",
           "scripts/i32_count_u64_count_joint_contract_audit.py",
           "scripts/i32_f64_ptr_three_lane_joint_contract_audit.py",
           "scripts/i32_f64_u64_three_lane_joint_contract_audit.py",
           "scripts/i32_i64_f64_three_lane_joint_contract_audit.py",
           "scripts/i32_i64_ptr_three_lane_joint_contract_audit.py",
           "scripts/i32_i64_u64_three_lane_joint_contract_audit.py",
           "scripts/i32_u64_ptr_three_lane_joint_contract_audit.py",
           "scripts/i64_count_ptr_count_joint_contract_audit.py",
           "scripts/i64_count_return_joint_contract_audit.py",
           "scripts/i64_count_u64_count_joint_contract_audit.py",
           "scripts/i64_f64_ptr_three_lane_joint_contract_audit.py",
           "scripts/i64_u64_f64_three_lane_joint_contract_audit.py",
           "scripts/i64_u64_ptr_three_lane_joint_contract_audit.py",
           "scripts/ocaml_i18n_localization_library_surface_audit.py",
           "scripts/ocaml_int32_surface_audit.py",
           "scripts/ocaml_int64_surface_audit.py",
           "scripts/ocaml_ppx_camlp4_surface_audit.py",
           "scripts/u64_count_ptr_count_joint_contract_audit.py",
           "scripts/u64_count_return_joint_contract_audit.py",
           "scripts/wasm_mem_v2_audit.py",
           "test/io/inputs/utf8.txt",
           "test/threads_smoke/exit1.ml",
           "test/threads_smoke/smoke1.ml",
           "test/threads_smoke/smoke2.ml",
           "test/threads_smoke/smoke3.ml",
           "test/unix_probes/exec1.out",
           "test/unix_probes/exec1.sa",
           "test/unix_probes/exec2.out",
           "test/unix_probes/exec2.sa",
           "test/unix_probes/exec3.out",
           "test/unix_probes/exec3.sa",
           "test/unix_probes/spawn2.out",
           "test/unix_probes/spawn2.sa"]
KIND_FLOORS = {"ml": 293, "json": 32, "py": 30, "out": 4, "sa": 4,
               "sh": 2, "patch": 2, "yml": 1, "txt": 1,
               "cmi": 1, "cmo": 1}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
digit = [p for p in tracked if any(c.isdigit() for c in p)]
homes = collections.Counter(os.path.dirname(p) or "." for p in digit)
outside = [p for p in digit if os.path.dirname(p) not in SUITE_HOMES]


def kind_of(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[1] if "." in base else "(none)"


kinds = collections.Counter(kind_of(p) for p in digit)

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("digit paths at least 371", len(digit) >= 371,
      "%d digit paths" % len(digit))
check("numbered-suite digit homes at least current counts",
      all(homes[h] >= n for h, n in SUITE_HOMES.items()),
      str({h: homes[h] for h in SUITE_HOMES}))
check("digit paths outside numbered suites are exactly 48",
      len(outside) == 48, "%d: %s" % (len(outside), outside))
check("outside digit paths are the known 48",
      sorted(outside) == sorted(OUTSIDE), str(sorted(outside)))
check("outside digit homes are the known counts",
      collections.Counter(os.path.dirname(p) for p in outside)
      == collections.Counter({"patches": 5, "test/unix_probes": 8,
                              "test/threads_smoke": 4, "scripts": 29,
                              ".github/workflows": 1,
                              "test/io/inputs": 1}),
      str(dict(collections.Counter(os.path.dirname(p)
                                   for p in outside))))
check("no directory segment carries a digit",
      not [p for p in tracked
           if any(any(c.isdigit() for c in seg)
                  for seg in p.split("/")[:-1])],
      str([p for p in tracked
           if any(any(c.isdigit() for c in seg)
                  for seg in p.split("/")[:-1])]))
check("no basename outside numbered suites starts with a digit",
      not [p for p in tracked
           if os.path.basename(p)[0].isdigit()
           and os.path.dirname(p) not in SUITE_HOMES],
      str([p for p in tracked
           if os.path.basename(p)[0].isdigit()
           and os.path.dirname(p) not in SUITE_HOMES]))
check("digit kinds are exactly the known kinds",
      set(kinds) == set(KIND_FLOORS), str(dict(kinds)))
check("digit kind counts at least current floors",
      all(kinds[k] >= n for k, n in KIND_FLOORS.items()),
      str(dict(kinds)))
check("patches digit files name a three-digit ococ baseline",
      all(re.search(r"\d{3}", os.path.basename(p))
          for p in digit if p.startswith("patches/")),
      str([p for p in digit if p.startswith("patches/")
           and not re.search(r"\d{3}", os.path.basename(p))]))
check("this audit itself is tracked and digit-free",
      "scripts/tracked_digit_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_digit_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_digit_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
