#!/usr/bin/env python3
"""Audit: test/dce_cache.py's incremental-DCE honesty is claimed.

test/dce_cache.py is the incremental DCE summary-cache and
split-index gate: dropping the last reference to a library
function must kill its whole subtree even on a summary cache
hit, restoring it must revive it, growth past the slot region
must keep symbolic-slot summaries printing right offsets, and
every cached build must match the same build with the summary
cache off byte for byte.  The split index must cut the same
chunks as the text and a stale index must be refused.  Packed
summary widths, torn summaries, the warmer, the .cmi stat
stamp and the meta index each get the same treatment.  No
audit referenced the file.
Red probe 2026-12-31: weakening the dropped-reference subtree
kill, the cached-vs-uncached byte identity and the warmer
hit/computed bar each to True left scripts_catalog,
ci_audit_wiring, gate_coverage, python_source_surface,
gitignore and script_surface all green -- the gate could stop
proving the cache cannot lie and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and LIB fixture shape exact;
- build clears frontend cache only, stats/keep-sa env exact;
- same_without_summary_cache byte identity exact;
- cold output, library kept, split index written and used;
- dropped reference kills subtree, summaries really hit;
- restored reference revives, growth past slot region exact;
- carry chains fragments == whole file byte identity;
- index chunks == text chunks, index binary runs;
- stale index refused for the text, manifest items_from text;
- packed widths crossing one-byte boundary, exact answer;
- torn summaries recompute, at least 4 on disk to tear;
- warmer queued, hit > 100 and computed <= 10, unwarmed
  computes > 100, warmed == unwarmed bytes, default and
  one-job stay unwarmed;
- cmi stamp warm/touched/corrupt/truncated/pruned exact;
- meta index written/touched/corrupt/pruned/off exact;
- EXPECTED_TOTAL=41 pinned with the case-total gate before
  the summary (red probe: deleting the dropped-reference-build
  and warmed-cold-build checks, 41 to 39, left this audit
  green; the total gate now fails loud instead);
- summary and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dce_cache_surface_audit.py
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


text = read("test/dce_cache.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Incremental DCE and the split index, '
                      'tested for the ways they can lie.')
check("import surface exact",
      [l for l in code if l.startswith("import ")]
      == ["import json", "import os", "import shutil",
          "import subprocess", "import sys", "import re",
          "import re", "import glob"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_dce_cache")' in code)
check("LIB fixture exact",
      "let zzz_helper x = x * 3 + 1" in code
      and "let zzz_f x = zzz_helper x + 1" in code
      and "let zzz_use () = zzz_data.(3)" in code
      and any(c.endswith("for i in range(120))")
              and "entry-%d-%s" in c for c in code))
check("build env and frontend-cache clear exact",
      'shutil.rmtree(os.path.join(proj, "_ocaml_sa_build",' in code
      and '".frontend-cache"), ignore_errors=True)' in code
      and 'env = {"OCAML_SA_DCE_STATS": "1", '
          '"OCAML_SA_SEPARATE_STATS": "1",' in code
      and '"OCAML_SA_KEEP_SA": "1"}' in code)
check("cached vs uncached byte identity exact",
      'r = build({"OCAML_SA_NO_DCE_CACHE": "1", '
      '"OCAML_SA_JOBS": "1"})' in code
      and 'check(name + ": cached .sa == uncached serial .sa",' in code
      and 'r.returncode == 0 and open(out + ".sa", "rb").read() '
          '== cached,' in code
      and sum(c.startswith('same_without_summary_cache("')
              for c in code) == 6)
check("cold build output and library kept exact",
      'run([out]).stdout.startswith("122 entry-3-")' in code
      and 'and run([out]).stdout.endswith(" side\\n"), '
          'repr(run([out]).stdout))' in code
      and 'check("cold keeps the library", '
          'b"zzz_helper" in open(out + ".sa", "rb").read())' in code)
check("split index written and used exact",
      'check("split index written and used",' in code
      and 'os.path.exists(out + ".sa.idx") and '
          '"items from index" in r.stderr,' in code)
check("dropped reference kills subtree exact",
      'check("dropped reference kills the subtree",' in code
      and 'b"zzz_helper" not in sa and b"zzz_data" not in sa'
      in code
      and 'and b"entry-3-" not in sa)' in code
      and 'check("dropped reference output", '
          'run([out]).stdout == "side\\n")' in code)
check("summaries really hit exact",
      'check("summaries really hit", " hit / " in r.stderr' in code
      and 'and not r.stderr.count("summaries 0 hit"), '
          'r.stderr[-400:])' in code)
check("restored reference revives exact",
      'check("restored reference revives it",' in code
      and 'r.returncode == 0 and b"zzz_helper" in '
          'open(out + ".sa", "rb").read()' in code
      and 'and run([out]).stdout.startswith("125 entry-3-"),'
      in code)
check("growth past slot region exact",
      '"let grown_%d = %d\\n" % (i, i * 11) '
      'for i in range(80)))' in code
      and 'and run([out]).stdout.startswith("991 entry-3-"),'
      in code)
check("carry chains fragments == whole file exact",
      'check("carry chains: fragments == whole file",' in code
      and "r1.returncode == r2.returncode == r3.returncode == 0"
      in code
      and 'and open(os.path.join(WORK, "many.sa"), "rb").read()'
      in code
      and '== open(os.path.join(WORK, "many.whole.sa"), '
          '"rb").read(),' in code
      and '\'"w%d-%d"\' % (i, j) for j in range(12))) '
          'for i in range(160))' in code)
check("index chunks == text chunks exact",
      'check("index chunks == text chunks",' in code
      and "r_idx.returncode == r_txt.returncode == 0" in code
      and "and names_idx == names_txt" in code
      and '== open(os.path.join(d_txt, n), "rb").read()' in code
      and '{"OCAML_SA_NO_SPLIT_INDEX": "1"})' in code)
check("stale index refused exact",
      'check("stale index refused for the text",' in code
      and 'r.returncode == 0 and "does not describe" in r.stderr'
      in code
      and 'and man.get("items_from") == "text"' in code
      and 'f.write(b"// touched after the index was written\\n")'
      in code)
check("packed widths exact",
      '"".join("let h%d x = x + %d\\n" % (i, i) '
      'for i in range(320))' in code
      and '% "; ".join(str(i * 7) for i in range(600))' in code
      and 'want = str(sum(range(320)) + 399 + 599 * 7) + "\\n"'
      in code
      and 'check("packed widths build and answer",' in code)
check("torn summaries recompute exact",
      'check("summaries on disk to tear", len(summaries) >= 4,'
      in code
      and "fh.truncate(10)" in code
      and 'check("torn summaries recompute and answer",' in code)
check("warmer bars exact",
      'r = warm_build({"OCAML_SA_DCE_WARM": "4"})' in code
      and 'check("warmer queued the bundle and the units",' in code
      and '"dce warmer:" in r.stderr and '
          '"fragments queued" in r.stderr,' in code
      and 'check("warmed summaries are the ones the pass reads",'
      in code
      and "hit > 100 and computed <= 10," in code
      and "r.returncode == 0 and computed0 > 100," in code
      and 'check("warmed .sa == unwarmed .sa",' in code
      and 'open(warm_out + ".sa", "rb").read() == warmed_sa)'
      in code)
check("warmer default and one-job unwarmed exact",
      'check("the default stays unwarmed and still agrees",'
      in code
      and 'check("one job stays serial and still agrees",' in code
      and code.count('r.returncode == 0 and "dce warmer:" '
                     'not in r.stderr') == 2)
check("cmi stamp matrix exact",
      'check("cmi stamp: warm build writes no .cmi",' in code
      and 'check("cmi stamp: touched .cmi still hits by hash",'
      in code
      and 'check("cmi stamp: same-size corrupted .cmi is '
          'rewritten",' in code
      and 'check("cmi stamp: truncated .cmi is rewritten",'
      in code
      and 'check("cmi stamp: pruned .cmi is rewritten",' in code
      and sum("written == 0 and hits >= 3" in c for c in code) == 2
      and sum("written >= 1" in c for c in code) == 3)
check("meta index matrix exact",
      'check("meta index: written beside the unit cache",'
      in code
      and 'check("meta index: touched .unit still answers",'
      in code
      and 'check("meta index: corrupt index falls back to '
          'the entries",' in code
      and 'check("meta index: same-size corrupted meta '
          'recomputes",' in code
      and 'check("meta index: pruned .unit recomputes",' in code
      and 'check("meta index: switched off answers the same",'
      in code
      and 'r = build({"OCAML_SA_NO_META_INDEX": "1"})' in code
      and code.count('and open(out + ".sa", "rb").read() '
                     '== sa_before,') == 5)
check("expected total and case-total gate exact",
      "EXPECTED_TOTAL = 41" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code
      and "% (passed + len(failed), EXPECTED_TOTAL))" in code
      and text.count('check("') == 35)
check("summary and exit shape exact",
      'print("dce-cache: %d passed, %d failed" % '
      '(passed, len(failed)))' in code
      and "return 1 if failed else 0" in code
      and code[-1] == "sys.exit(main())")
check("README scripts index lists this audit",
      "scripts/dce_cache_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/dce_cache_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
