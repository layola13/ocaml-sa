#!/usr/bin/env python3
"""Audit: spawn census classification and review numbers exact.

scripts/spawn_census.py is the v1 source-text census of
Unix.fork sites against the spawn unlock checklist, and
scripts/spawn_census_typed.py reads the v2 Typedtree census
into the review table (hits, fallbacks, reason distribution,
single-reason counts, R10 increments).  Neither had a load-
bearing pin; the v1 self-test is not wired into ci.yml.  Red
probe 2026-12-31: dropping execvp from the r1-sh-fallback
kinds, removing r1-sh-fallback from PRECEDENCE, disabling the
_build skip, dropping col from the typed dedup key and
counting only the first reason per site in the typed
distribution all left scripts_catalog 1164/1164 and
python_source_surface 15/15 green, while the v1 self-test
fell to 8/10.  Each is silent in the numbers a review reads:
an execvp site counted as a hit overstates what spawn can
take, a precedence change renames the primary reason, _build
copies double-count sites, a dedup key without col merges
distinct sites on one line, and a first-reason distribution
hides every secondary blocker.

Pinned, 2026-12-31:
- v1 shebang, imports exact, RULE_VERSION 1, usage lines;
- PRECEDENCE list exact and in order, STD_SLOTS 0/1/2,
  FORBIDDEN and WRITE_HEADS inventories exact;
- strip_noise: nested comments blanked, string tokens
  DEVNULL/EMPTYSTR/STR, char literal CHR, newlines kept;
- split_top depth-zero split with ;; guard, unwrap_parens
  only strips a fully wrapping pair;
- handler shape: trailing _exit/exit 127, exit is exit-form,
  silent handler is handler-form, one prerr line is ok,
  non-underscore pattern is handler-form, bare exec is
  handler-form;
- child classification: double-fork, shared-state on := and
  incr/decr, forbidden-stmt, devnull let flattening, dup2
  std slot vs dup2-nonstd, close std/devnull vs fd-unproven,
  List.iter close fd-unproven, chdir/setsid dup-stmt,
  exec kinds with execvp/execvpe r1-sh-fallback, empty-argv,
  statements after exec child-continues, openfile, child-
  write heads, unknown statement child-continues;
- setsid+setpgid, chdir before stderr dup is chdir-first,
  no exec is no-exec, stmt-try recorded;
- census_text: fork site regex, 0-branch shapes (indented
  and same-line), fork-shape fallback, child branch ends at
  branch indent no deeper, verdict hit only with no reasons,
  reasons sorted by PRECEDENCE;
- census_paths: *.ml rglob sorted, _build skipped, files
  counted, read errors ignored, the same file reached
  through overlapping paths counted once (resolved dedup,
  so a directory plus a file inside it never doubles its
  sites in the distributions);
- SELF_TESTS inventory exact (10 cases, names and expected
  verdict/primary), self_test exit 1 on any failure;
- main: --self-test first, --json flag, non-flag paths, no
  paths prints doc and returns 2, summary keys exact, hits/
  fallbacks arithmetic, primary and all-reasons counters,
  text report shape, returns 0; argv is strict (an unknown
  or repeated flag is refused by name at exit 2 instead of
  silently swallowed -- --jsoon used to exit 0 with the text
  report; --self-test takes no paths and no --json), every
  path must exist (named at exit 2, no traceback), and a
  census scanning 0 files dies loud instead of reporting
  0 sites like a clean tree;
- typed shebang, imports exact, load dedup key file/line/
  col with differing-duplicate warning to stderr, blank
  lines skipped, sorted by file/line/col;
- typed distribution counts every reason per site;
- typed record shape: torn JSON, non-object, string reasons
  and hit-with-reasons refused by file:line, plan.exec null
  (a producer shape) displays instead of crashing; hit is the
  producer's exact equivalence (no reasons and a plan), so a
  denied hit, a repeated reason, line/col outside the source
  and a non-string plan.close are refused too, and an empty
  or unreadable census dies loud instead of reporting 0 sites
  like a clean program;
- typed main arguments exact (census, --previous, --root,
  --only), only-filter applied to current and previous,
  rule/enabled line, sites/units/hits/fallbacks/plans line,
  per-reason alone count, root strip, plan field shape,
  HIT marker, R10 increment signs and per-reason deltas;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/spawn_census_surface_audit.py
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


src = read("scripts/spawn_census.py")
lines = src.splitlines()
code = code_lines(src)
tsrc = read("scripts/spawn_census_typed.py")
tlines = tsrc.splitlines()
tcode = code_lines(tsrc)

check("spawn_census shebang, imports, rule version, usage exact",
      lines[0] == "#!/usr/bin/env python3"
      and [l for l in code if l.startswith("import ")
           or l.startswith("from ")]
      == ["import json", "import re", "import sys",
          "from collections import Counter",
          "from pathlib import Path"]
      and "RULE_VERSION = 1" in code
      and "Usage: spawn_census.py [--json] PATH [PATH ...]" in lines
      and "       spawn_census.py --self-test" in lines)
check("PRECEDENCE exact and in order",
      '    "double-fork", "child-continues", "no-exec", "r1-sh-fallback",'
      in lines
      and '    "exit-form", "handler-form", "child-write", "dup2-nonstd",'
      in lines
      and '    "chdir-first", "fd-unproven", "shared-state", "forbidden-stmt",'
      in lines
      and '    "openfile", "stmt-try", "setsid-setpgid", "dup-stmt", "empty-argv",'
      in lines
      and '    "fork-shape",' in lines)
check("STD_SLOTS, FORBIDDEN, WRITE_HEADS inventories exact",
      'STD_SLOTS = {"Unix.stdin": 0, "Unix.stdout": 1, "Unix.stderr": 2}'
      in code
      and '"Unix.signal", "Unix.sigprocmask", "Unix.umask", "Unix.chroot",'
      in code
      and '"Unix.setuid", "Unix.setgid", "Unix.ioctl", "Unix.fcntl",'
      in code
      and '"Unix.pipe", "at_exit", "Unix.setitimer", "Unix.alarm", "Unix.putenv",'
      in code
      and '"output_string", "output_bytes", "print_string", "print_endline",'
      in code
      and '"prerr_string", "prerr_endline", "flush", "Unix.write",'
      in code
      and '"Unix.write_substring", "Printf.fprintf", "Printf.printf",'
      in code)
check("strip_noise tokens and newline preservation exact",
      'token = ("DEVNULL" if text == "/dev/null"' in code
      and 'else "EMPTYSTR" if text == "" else "STR")' in code
      and 'out.append(" CHR ")' in code
      and 'out.append("\\n" * src[i:j + 1].count("\\n"))' in code
      and "depth += 1" in code and "depth -= 1" in code)
check("split_top and unwrap_parens guards exact",
      'if ch == sep and depth == 0 and not text.startswith(";;", i):'
      in code
      and "return [p.strip() for p in parts if p.strip()]" in code
      and "if depth == 0 and idx != len(text) - 1:" in code
      and "if not ok or depth != 0:" in code)
check("handler shape: exit 127 forms, silent and bare exec",
      'tail = re.search(r";\\s*(Unix\\._exit|exit)\\s+127\\s*$", text)'
      in code
      and 'if tail.group(1) == "exit":' in code
      and code.count('reasons.add("exit-form")') == 2
      and code.count('reasons.add("handler-form")') == 6
      and 'notes.append("bare exec without prerr/_exit handler")' in code
      and 'if pat != "_":' in code)
check("child blockers: double-fork, shared-state, forbidden",
      'if "Unix.fork" in text:' in code
      and 'reasons.add("double-fork")' in code
      and 'if ":=" in text or re.search(r"\\b(incr|decr)\\b", text):'
      in code
      and 'reasons.add("shared-state")' in code
      and "for bad in FORBIDDEN:" in code
      and 'reasons.add("forbidden-stmt")' in code)
check("devnull let flattening exact",
      'r"let\\s+(\\w+)\\s*=\\s*Unix\\.openfile\\s+DEVNULL\\b(.*)\\bin\\b(.*)$",'
      in code
      and "devnull_vars.add(lm.group(1))" in code
      and "stmts = [s for s in flat if s]" in code)
check("dup2/close slot rules and fd-unproven exact",
      'reasons.add("dup2-nonstd")' in code
      and 'elif fd in devnull_vars:' in code
      and code.count('reasons.add("fd-unproven")') == 2
      and 'notes.append("List.iter Unix.close")' in code
      and code.count('reasons.add("dup-stmt")') == 4)
check("exec kinds: execvp/execvpe r1, empty-argv, continues",
      'elif re.match(r"Unix\\.exec(v|ve|vp|vpe)\\b", s):' in code
      and 'if kind in ("execvp", "execvpe"):' in code
      and 'reasons.add("r1-sh-fallback")' in code
      and 'if "[||]" in s or "EMPTYSTR" in s:' in code
      and 'reasons.add("empty-argv")' in code
      and "if idx != len(stmts) - 1:" in code)
check("openfile, child-write, unknown statement fallbacks",
      'elif s.startswith("Unix.openfile"):' in code
      and 'reasons.add("openfile")' in code
      and "for w in WRITE_HEADS):" in code
      and 'reasons.add("child-write")' in code
      and 'reasons.add("child-continues")' in code
      and 'reasons.add("stmt-try")' in code)
check("setsid-setpgid, chdir-first, no-exec exact",
      "if setsid and setpgid:" in code
      and 'reasons.add("setsid-setpgid")' in code
      and "and chdir_at < stderr_at:" in code
      and 'reasons.add("chdir-first")' in code
      and "if exec_at is None:" in code
      and 'reasons.add("no-exec")' in code)
check("census_text site shape, fork-shape, verdict, ordering",
      'for m in re.finditer(r"Unix\\.fork\\s*\\(\\)", clean):' in code
      and 'bm = re.match(r"\\s*with\\s*\\n(\\s*)\\|\\s*0\\s*->", after)'
      in code
      and 'bm = re.match(r"\\s*with\\s+0\\s*->", after)' in code
      and '"reasons": ["fork-shape"], "notes": []})' in code
      and "if indent is None or len(lm.group(1)) <= indent:" in code
      and '"verdict": "hit" if not reasons else "fallback",' in code
      and "key=lambda r: PRECEDENCE.index(r)" in code)
check("census_paths rglob, _build skip, file count exact",
      'targets = sorted(p.rglob("*.ml")) if p.is_dir() else [p]' in code
      and 'if "_build" in t.parts:' in code
      and "files += 1" in code
      and 'sites.extend(census_text(t.read_text(errors="ignore"),' in code
      and "return files, sites" in code)
check("SELF_TESTS inventory exact, self_test exit shape",
      [l for l in code if l.startswith('("') and l.endswith('",')]
      == ['("hit-execve-prerr",', '("r1-execvp",', '("chdir-first",',
          '("silent-handler",', '("exit-form",', '("fd-unproven",',
          '("dup2-nonstd",', '("child-continues",', '("fork-shape",',
          '("devnull-hit",']
      and 'print("self-test: %d/%d passed"' in code
      and "return 1 if failures else 0" in code)
check("main flags, no-paths exit 2, summary arithmetic exact",
      'if "--self-test" in flags:' in code
      and 'as_json = "--json" in flags' in code
      and 'flags = [a for a in argv if a.startswith("--")]' in code
      and 'paths = [a for a in argv if not a.startswith("--")]' in code
      and "return 2" in code
      and '"fallbacks": len(sites) - len(hits),' in code
      and 'primary = Counter(s["reasons"][0] for s in sites if s["reasons"])'
      in code
      and 'all_reasons = Counter(r for s in sites for r in s["reasons"])'
      in code
      and "sys.exit(main(sys.argv[1:]))" in code)
check("argv strict, paths exist, zero files loud, dedup exact",
      'unknown = [f for f in flags if f not in ("--json", "--self-test")]'
      in code
      and "if unknown or len(flags) != len(set(flags)):" in code
      and 'print("spawn_census: bad flag %s (want --json or --self-test, "'
      in code
      and "if paths or \"--json\" in flags:" in code
      and "if not Path(a).exists():" in code
      and 'print("spawn_census: %s does not exist" % a, file=sys.stderr)'
      in code
      and "if files == 0:" in code
      and 'print("spawn_census: no .ml files under %s" % ", ".join(paths),'
      in code
      and "key = t.resolve()" in code
      and "if key in seen:" in code
      and "seen.add(key)" in code
      and code.index("if unknown or len(flags) != len(set(flags)):")
      < code.index('if "--self-test" in flags:')
      < code.index("if not Path(a).exists():")
      < code.index("files, sites = census_paths(paths)")
      < code.index("if files == 0:"))
check("typed shebang, imports exact",
      tlines[0] == "#!/usr/bin/env python3"
      and [l for l in tcode if l.startswith("import ")]
      == ["import argparse", "import collections", "import json",
          "import os", "import sys"])
check("typed load dedup key, warning, sort exact",
      'key = (r["file"], r["line"], r["col"])' in tcode
      and "if key in sites and sites[key] != r:" in tcode
      and 'print("warning: site %s recorded twice, differently" % (key,),'
      in tcode
      and "file=sys.stderr)" in tcode
      and 'return sorted(sites.values(), key=lambda r: (r["file"], r["line"], r["col"]))'
      in tcode)
check("typed distribution counts every reason",
      "c = collections.Counter()" in tcode
      and 'c.update(s["reasons"])' in tcode
      and 'only = sum(1 for s in sites if s["reasons"] == [reason])'
      in tcode)
check("typed arguments and only-filter exact",
      [l for l in tcode if l.startswith("ap.add_argument")]
      == ['ap.add_argument("census")',
          'ap.add_argument("--previous", help="an earlier census, for R10\'s increments")',
          'ap.add_argument("--root", default="", help="strip this prefix from file names")',
          'ap.add_argument("--only", default="", help="keep sites whose file contains this")']
      and sum('if a.only in s["file"]]' in l for l in tcode) == 2)
check("typed headline numbers and plan shape exact",
      'hits = [s for s in sites if s["hit"]]' in tcode
      and 'plans = [s for s in sites if s["plan"]]' in tcode
      and any('len({s["unit"] for s in sites})' in l for l in tcode)
      and 'p["exec"]["kind"] if p["exec"] else "-",' in tcode
      and any('name[len(a.root):].lstrip("/")' in l for l in tcode)
      and any('"HIT" if s["hit"] else "   ",' in l for l in tcode))
check("typed R10 increment signs and deltas exact",
      '% (len(hits) - sum(1 for s in old if s["hit"]),' in tcode
      and '(len(sites) - len(hits)) - sum(1 for s in old if not s["hit"])))'
      in tcode
      and "for reason in sorted(set(now) | set(before)):" in tcode
      and any('"  %-24s %+d" % (reason, now[reason] - before[reason])'
              in l for l in tcode)
      and "sys.exit(main())" in tcode)
check("typed record shape refused by file and line, exec null legal",
      "def _check_record(path, lineno, r):" in tcode
      and 'bad("has reasons that is not a list of strings")' in tcode
      and 'bad("claims hit with reasons or without a plan, or denies "' in tcode
      and "for lineno, line in enumerate(f, 1):" in tcode
      and "_check_record(path, lineno, r)" in tcode
      and any("census line is not JSON" in l for l in tcode))
check("typed hit equivalence, dedup reasons, bounds, empty census loud",
      'if r["hit"] != (not r["reasons"] and plan is not None):' in tcode
      and 'if len(set(r["reasons"])) != len(r["reasons"]):' in tcode
      and 'bad("repeats a reason")' in tcode
      and 'if r["line"] < 1 or r["col"] < 0:' in tcode
      and 'bad("has plan.close that is not a list of strings")' in tcode
      and "if not sites:" in tcode
      and any("census has no records" in l for l in tcode)
      and any("cannot read census" in l for l in tcode))
check("README scripts index lists this audit",
      "scripts/spawn_census_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/spawn_census_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
