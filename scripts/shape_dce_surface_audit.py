#!/usr/bin/env python3
"""Audit: test/shape_dce.py's shape-reuse contract is claimed.

test/shape_dce.py is the shape-gated DCE reuse gate: a
same-length literal edit must hit the segment splice and
land the new literal, spliced chunks must be byte-identical
to a reuse-off full emit, a length-changing literal and a
truncated or foreign-header state file must miss loudly and
re-save, the eager-blobs / materialised-index /
name-lookup A/B switches must splice to the same chunks,
and a call-target (shape) edit must miss loudly on the
full pass.  No audit referenced the file.
Red probe 2026-12-31: weakening the spliced-chunks
byte-identity, the truncated-state loud miss and the
shape-edit loud miss each with or True left
scripts_catalog, ci_audit_wiring, gate_coverage and
python_source_surface all green -- the gate could stop
proving byte identity and loud misses and nothing would
say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and the lib/main fixture sources exact;
- build(): frontend cache cleared so elimination really
  runs, separate stats env, compile.sh --separate shape;
- cold build output 121 v6 and no hit claimed;
- same-length literal edit hits splice, output 124 v7;
- chunk_hashes over .units .sa md5 exact;
- reuse-off rebuild same output, spliced chunks
  byte-identical to full emit;
- length edit misses splice loudly, next edit splices;
- eager state blobs, materialised index and name-lookup
  switches splice hit with byte-identical chunks;
- truncated state (half) and foreign header (X) miss
  loudly, re-saved state splices again, outputs exact;
- shape edit (Lib.other) misses loudly, output 232 v82;
- EXPECTED_TOTAL=28 pinned with the case-total gate before
  the summary (red probe: deleting the literal-edit-build
  and shape-edit-build checks, 28 to 26, left this audit
  green; the total gate now fails loud instead);
- summary and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/shape_dce_surface_audit.py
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


text = read("test/shape_dce.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Shape-gated DCE reuse: a literal '
                      'edit hits, a shape edit misses.')
check("import surface exact",
      [l for l in code if l.startswith("import ")]
      == ["import hashlib", "import os", "import shutil",
          "import subprocess"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_shape_dce")' in code)
check("fixture sources exact",
      '"let helper x = x * 3 + 1\\n"' in code
      and '"let other x = x * 5 + 2\\n"' in code
      and '"  print_int (Lib.helper Lib.base); '
          'print_string \\" \\";\\n"' in code)
check("build clears frontend cache exact",
      'shutil.rmtree(os.path.join(proj, "_ocaml_sa_build",'
      in code
      and 'for f in (".frontend-key", '
          '".frontend-key.pending"):' in code
      and 'env = {"OCAML_SA_SEPARATE_STATS": "1"}' in code
      and 'return run([os.path.join(HERE, "compile.sh"), '
          '"--separate",' in code)
check("cold build exact",
      'check("cold output", run([out]).stdout == '
      '"121 v6\\n",' in code
      and 'check("cold saves state, no hit claimed",' in code
      and '"dce shape: hit" not in r.stderr, '
          'r.stderr[-300:])' in code)
check("literal edit splice hit exact",
      'check("literal edit hits segment splice",' in code
      and code.count('"dce splice: hit" in r.stderr, '
                     'r.stderr[-400:])') == 6
      and 'run([out]).stdout == "124 v7\\n", '
          'repr(run([out]).stdout))' in code)
check("chunk hashes exact",
      "units = out + \".units\"" in code
      and "f: hashlib.md5(open(os.path.join(units, f), "
          "\"rb\").read()).hexdigest()" in code
      and 'for f in sorted(os.listdir(units)) '
          'if f.endswith(".sa")' in code)
check("reuse-off byte identity exact",
      'r = build({"OCAML_SA_SHAPE_DCE": "0"})' in code
      and 'check("spliced chunks byte-identical to '
          'full emit",' in code
      and "chunk_hashes() == spliced," in code
      and code.count("chunk_hashes() == spliced,") == 3)
check("length edit loud miss then splice exact",
      'check("length edit misses splice loudly",' in code
      and code.count('"dce splice: miss" in r.stderr, '
                     'r.stderr[-400:])') == 3
      and 'check("length edit output", run([out]).stdout '
          '== "124 v77\\n",' in code
      and 'check("next literal edit output", '
          'run([out]).stdout == "127 v78\\n",' in code)
check("eager blobs A/B exact",
      'r = build({"OCAML_SA_NO_STATE_BLOBS": "1"})' in code
      and 'check("eager state blobs splice hit",' in code
      and 'check("eager spliced chunks byte-identical to '
          'full emit",' in code
      and "r.returncode == 0 and chunk_hashes() == spliced,"
      in code)
check("materialised index and name-lookup A/B exact",
      'r = build({"OCAML_SA_NO_INDEX_STREAM": "1"})' in code
      and 'check("materialised index chunks '
          'byte-identical",' in code
      and 'r = build({"OCAML_SA_NO_SPLICE_POSITIONAL": "1"})'
      in code
      and 'check("name-lookup chunks byte-identical",'
      in code)
check("truncated state loud miss exact",
      '"dce", "shape-state.dce")' in code
      and "f.truncate(os.path.getsize(state) // 2)" in code
      and 'check("truncated state misses loudly",' in code
      and 'check("re-saved state splices again",' in code
      and 'check("re-saved state output", run([out]).stdout == "136 v81\\n",' in code)
check("foreign header loud miss exact",
      'f.write(b"X")' in code
      and 'check("foreign state header misses loudly",'
      in code
      and 'run([out]).stdout == "139 v82\\n", '
          'repr(run([out]).stdout))' in code)
check("shape edit loud miss exact",
      '"  print_int (Lib.other Lib.base); '
      'print_string \\" \\";\\n"' in code
      and 'check("shape edit misses loudly",' in code
      and '"dce shape: miss" in r.stderr, '
          'r.stderr[-400:])' in code
      and 'check("shape edit output", run([out]).stdout == "232 v82\\n",' in code)
check("expected total and case-total gate exact",
      "EXPECTED_TOTAL = 28" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code
      and "% (passed + len(failed), EXPECTED_TOTAL))" in code
      and text.count('check("') == 28)
check("summary and exit shape exact",
      'print("shape-dce: %d passed, %d failed" % '
      '(passed, len(failed)))' in code
      and "return 1 if failed else 0" in code
      and code[-1] == "raise SystemExit(main())")
check("README scripts index lists this audit",
      "scripts/shape_dce_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/shape_dce_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
