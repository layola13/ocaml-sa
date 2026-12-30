#!/usr/bin/env python3
"""Audit: test/cmi_repro.py's .cmi reproducibility is claimed.

test/cmi_repro.py is the forkserver .cmi cache byte-
reproducibility gate: the same project at one, two and
four jobs, with the server .cmi cache on at a threshold
that caches everything, with the pool off and with no
cache at all, and with each hot layer deleted under the
others, must write identical .cmi bytes and identical SA
chunks; stock ocamlc must keep reading the canonical
files CRCs included; and an unrelated unit's interface
edit must not move a neighbour's .cmi.  No audit
referenced the file.
Red probe 2026-12-31: weakening the per-label .cmi
byte-identity, the stock-ocamlc canonical read and the
unrelated-edit neighbour check each to True left
scripts_catalog, ci_audit_wiring, gate_coverage and
python_source_surface all green -- the gate could stop
proving byte identity and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths exact;
- fixture shape: diamond, unrelated branch, include and
  alias, functor with destructive substitution, GADT,
  open type, polymorphic variants, inline record,
  recursive and first-class modules, lone interface;
- snapshot reads .cmi and .sa chunk bytes exact;
- build_it cold clears build dir, units and outputs,
  compile.sh --separate --project shape exact;
- base jobs2, output 7 1 8 4 2,3, exactly 8 .cmi files;
- stock ocamlc -stop-after typing reads canonical .cmi;
- jobs1/jobs4/cmi-cache x3/no-pool/no-cache-at-all
  matrix exact, .cmi and SA byte identity per label;
- warm, fragments-deleted and cmi-deleted hot layers
  byte-identical to base;
- unrelated edit leaves base/mid/store/lone .cmi, moves
  side.cmi, output unchanged;
- summary and exit shape exact;
- EXPECTED_TOTAL=40 case-total gate and build_it's per-label
  build check exact (red probe: deleting that one check site,
  12 runtime checks, left this audit green before the pin);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/cmi_repro_surface_audit.py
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


text = read("test/cmi_repro.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The .cmi cache in the forkservers, '
                      'held to byte reproducibility.')
check("import surface exact",
      [l for l in code if l.startswith("import ")]
      == ["import os", "import shutil", "import subprocess",
          "import sys"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_cmi_repro")' in code)
check("fixture history-leak shapes exact",
      "type _ gadt = Int : int gadt | Str : string gadt" in code
      and "module type S1 = S with type t := int" in code
      and "type open_t += A of int | B" in code
      and "include Base.M" in code
      and "module A2 = Base" in code
      and "module rec Rec : sig val f : int -> int end = struct"
      in code
      and "let first_class (module X : S1) = X.Sub.f X.zero"
      in code)
check("fixture units exact",
      all(('"%s": """\\' % n) in code for n in
          ("base.ml", "mid.ml", "side.ml", "side2.ml",
           "store.mli", "store.ml", "lone.mli", "top.ml",
           "main.ml")))
check("snapshot bytes exact",
      'for f in sorted(os.listdir(build)) '
      'if f.endswith(".cmi")}' in code
      and 'for f in sorted(os.listdir(d)) '
          'if f.endswith(".sa")}' in code
      and "return cmis, chunks" in code)
check("build_it cold clear and compile shape exact",
      "shutil.rmtree(build, ignore_errors=True)" in code
      and 'shutil.rmtree(out + ".units", ignore_errors=True)'
      in code
      and 'r = run([os.path.join(HERE, "compile.sh"), '
          '"--separate",' in code
      and '"--project", proj, "-o", out], env)' in code)
check("base build output and cmi count exact",
      'base = build_it("jobs2", {"OCAML_SA_JOBS": "2"})' in code
      and 'check("output", run([out]).stdout == '
          '"7 1 8 4 2,3\\n",' in code
      and 'check("every unit wrote a .cmi", '
          'len(base[0]) == 8,' in code)
check("stock ocamlc reads canonical cmi exact",
      'for f in ("mid.ml", "top.ml", "main.ml", "store.ml"):'
      in code
      and 'rr = run(["ocamlc", "-c", "-no-keep-locs", '
          '"-I", build,' in code
      and '"-stop-after", "typing",' in code
      and "ok = ok and rr.returncode == 0" in code
      and 'check("stock ocamlc reads the canonical .cmi '
          'files", ok)' in code)
check("jobs and cache matrix exact",
      '("jobs1", {"OCAML_SA_JOBS": "1"}),' in code
      and '("jobs4", {"OCAML_SA_JOBS": "4"}),' in code
      and code.count('"OCAML_SA_CMI_CACHE": "1",') == 3
      and code.count('"OCAML_SA_CMI_HOT": "1"}),') == 3
      and '"OCAML_SA_NO_WORKER_POOL": "1"}),' in code
      and '"OCAML_SA_NO_CACHE": "1"})):' in code)
check("per-label byte identity exact",
      'check(label + " .cmi bytes identical", '
      'snap and snap[0] == base[0])' in code
      and 'check(label + " SA chunks identical", '
          'snap and snap[1] == base[1])' in code)
check("warm bytes identical exact",
      'snap = build_it("warm", {"OCAML_SA_JOBS": "2"}, '
      'cold=False)' in code
      and 'check("warm bytes identical", snap == base)' in code)
check("fragments-deleted byte identity exact",
      'shutil.rmtree(os.path.join(build, ".unit-cache"), '
      'ignore_errors=True)' in code
      and 'snap = build_it("fragments-deleted", '
          '{"OCAML_SA_JOBS": "4"}, cold=False)' in code
      and 'check("fragments-deleted .cmi identical", '
          'snap and snap[0] == base[0])' in code
      and 'check("fragments-deleted SA identical", '
          'snap and snap[1] == base[1])' in code)
check("cmi-deleted byte identity exact",
      'snap = build_it("cmi-deleted", '
      '{"OCAML_SA_JOBS": "1"}, cold=False)' in code
      and 'check("cmi-deleted .cmi identical", '
          'snap and snap[0] == base[0])' in code
      and 'check("cmi-deleted SA identical", '
          'snap and snap[1] == base[1])' in code)
check("unrelated edit neighbours exact",
      'f.write("let extra = 11\\n")' in code
      and 'for unit in ("base.cmi", "mid.cmi", "store.cmi", '
          '"lone.cmi"):' in code
      and "snap[0][unit] == base[0][unit])" in code
      and 'check("unrelated edit moves side.cmi",' in code
      and 'snap[0]["side.cmi"] != base[0]["side.cmi"])' in code)
check("unrelated edit output exact",
      code.count('run([out]).stdout == "7 1 8 4 2,3\\n")')
      == 1
      and 'check("unrelated edit output",' in code)
check("case total gate exact",
      "EXPECTED_TOTAL = 40" in code
      and 'check(label + " build", r.returncode == 0,' in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code)
check("summary and exit shape exact",
      'print("cmi-repro: %d passed, %d failed%s"' in code
      and "return 1 if failed else 0" in code
      and code[-1] == "sys.exit(main())")
check("README scripts index lists this audit",
      "scripts/cmi_repro_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/cmi_repro_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
