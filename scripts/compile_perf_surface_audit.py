#!/usr/bin/env python3
"""Audit: test/compile_perf.py's cache-honesty contract is claimed.

test/compile_perf.py is the gate for the ways a compile cache can
lie: stock ocamlc reads the frontend's .cmi files, a comment-only
edit recompiles one unit and nothing downstream, an interface
change reaches downstream, a warm rebuild is served from cache
and still runs, streamed chunks are byte-identical to kept-.sa
chunks, the linker is part of the build stamp, edits/restores do
not poison any cache layer, the backend cache serves deleted
units but misses cold, sharded and serial graphs agree byte for
byte, and the splitter's label guard refuses a missing label
while ignoring one inside string data.  No audit pinned those
assertions (only an exec-module count elsewhere).  Red probe
2026-12-31: deleting the warm-frontend-hit and comment-chunks-
identical checks (49 to 47 call sites) left the file compiling
with no total gate -- check() only counted derived passed/failed,
so the cache-honesty claims could shrink and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring claim and import surface exactly;
- HERE/WORK paths and EXPECTED_TOTAL 47 with the counter in
  check() and the case-total gate before the summary;
- all 49 check names in order (label guard twice each, 47 run);
- cold/warm/comment/keep-sa/linker/edit/restore anchors;
- .mli comment and interface-change downstream anchors;
- locs project: equal/length-changing edits, reverted and
  deleted-units backend-cache hits, cold-cache misses, new
  exported value, breaking change refused plus recovery;
- sharded graph byte agreement and stock syntax diagnostic;
- label guard both directions;
- summary line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/compile_perf_surface_audit.py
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


text = read("test/compile_perf.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The compile-time cuts, tested for the '
                      'ways a cache can lie.')
check("import surface exact",
      [l for l in code if l.startswith("import ")]
      == ["import importlib.util", "import os", "import re",
          "import shutil", "import subprocess", "import sys",
          "import json as _json"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_compile_perf")' in code)
check("EXPECTED_TOTAL 47 and counter exact",
      "EXPECTED_TOTAL = 47" in code
      and "checks = [0]" in code
      and "checks[0] += 1" in code)
check("check names in order exact",
      re.findall(r'check\("([^"]+)"', text)
      == ['cold build', 'cold output', 'cold writes no whole .sa',
          "stock ocamlc reads the frontend's .cmi files",
          'warm build', 'warm runs no frontend at all',
          'warm frontend hit', 'warm skips frontend and splitter',
          'warm output', 'comment build',
          'comment recompiles one unit, no cmi',
          'comment chunks identical',
          'comment backend and ld cutoff', 'keep-sa build',
          'keep-sa chunks == streamed chunks',
          'streamed build removes stale .sa',
          'linker switch relinks with ld',
          'linker switch back relinks', 'edit build',
          'edit output', 'restore build',
          'restore output (cache not poisoned)',
          'mli comment shifts no downstream cmi',
          'interface change reaches downstream',
          'locs cold build', 'locs cold output',
          'backend batch ran cold',
          'equal-length body edit recompiles one cmi',
          'equal-length output',
          'length-changing body edit recompiles one cmi',
          'length-changing output (no stale downstream, '
          'no CRC clash)',
          'reverted chunk served by the default backend cache',
          'reverted output',
          'deleted units served whole by the default backend '
          'cache',
          'rebuilt output', 'cold backend cache misses every chunk',
          'fresh backend cache serves deleted units',
          'cold-cache rebuilt output',
          'new exported value reaches downstream cmi',
          'new value output',
          'breaking interface change is refused, not cached over',
          'recovery after a refused build', 'sharded graph builds',
          'sharded and serial chunks agree byte for byte',
          'syntax error in a shard keeps the stock diagnostic',
          'label guard refuses missing',
          'label guard refuses missing',
          'label guard ignores string data',
          'label guard ignores string data'])
check("cold and stock cmi anchors exact",
      'check("cold writes no whole .sa", '
      'not os.path.exists(out + ".sa"))' in text
      and 'run(["ocamlc", "-c", "-no-keep-locs", "-I", build,' in text
      and '"-stop-after", "typing",' in text)
check("warm cache anchors exact",
      '"single typing" not in r.stderr and "cmi:" not in r.stderr'
      in text
      and '"cache hit" in r.stderr' in text
      and '"frontend and splitter skipped" in r.stderr' in text)
check("comment cutoff anchors exact",
      '"1 compiled" in r.stderr and "0 .cmi written" in r.stderr'
      in text
      and 'check("comment chunks identical", '
          'chunks() == chunks_cold)' in text
      and '"chunks unchanged" in r.stderr and '
          '"ld skipped" in r.stderr' in text)
check("keep-sa and linker anchors exact",
      "OCAML_SA_KEEP_SA" in text
      and 'check("keep-sa chunks == streamed chunks", '
          'chunks() == chunks_cold)' in text
      and 'man.get("linker") == "ld"' in text
      and 'man.get("linker") == (shutil.which("ld.lld") or "ld")'
      in text)
check("edit restore outputs exact",
      'check("edit output", run([out]).stdout == "3 4,5\\n"'
      in text
      and '"restore output (cache not poisoned)"' in text
      and text.count('run([out]).stdout == "42 43,44\\n"') >= 5)
check("mli downstream anchors exact",
      'check("mli comment shifts no downstream cmi",' in text
      and "r.returncode == 0 and n == 1" in text
      and 'check("interface change reaches downstream",' in text
      and "r.returncode == 0 and n >= 3" in text)
check("locs edit anchors exact",
      "cmi_compiled(r.stderr) == 1" in text
      and text.count("cmi_compiled(r.stderr) == 1") == 2
      and 'run([out2]).stdout == "20010 6 20100\\n"' in text
      and "cmi_compiled(r.stderr) >= 3" in text)
check("backend cache anchors exact",
      "hits == files" in text and "misses == files" in text
      and '".backend-cache"' in text
      and "fallbacks == 0" in text)
check("breaking change refused exact",
      'r.returncode != 0 and "string" in (r.stderr + r.stdout)'
      in text
      and 'check("recovery after a refused build",' in text)
check("sharded graph anchors exact",
      'pad = "(* " + "x" * 12000 + " *)\\n"' in text
      and "r = build3(4)" in text and "r = build3(1)" in text
      and "sharded == serial" in text
      and '"Syntax error" in (r.stderr + r.stdout)' in text)
check("label guard both directions exact",
      'su.check_local_refs("t", ["    jmp .L_missing"])' in text
      and "Deep.Lost" in text
      and text.count("except SystemExit:") == 2)
check("case-total gate exact",
      "if checks[0] != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d" % '
          '(checks[0], EXPECTED_TOTAL))' in code)
check("summary and exit exact",
      'print("compile_perf: %d passed, %d failed" % '
      '(passed, len(failed)))' in text
      and "return 1 if failed else 0" in code
      and code[-1] == "sys.exit(main())")
check("README scripts index lists this audit",
      "scripts/compile_perf_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/compile_perf_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
