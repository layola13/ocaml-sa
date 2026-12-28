#!/usr/bin/env python3
"""Audit: the io/unix case-spec JSON surface is statically sound.

test/io/ and test/unix/ cases take an optional same-stem .json spec
(argv, env, stdin, fixtures, variants, ...). The two runners
validate pieces of it -- unknown fields, variants mixed with
top-level fields, a variant without a name, an unknown stdin mode
-- but only while the gate is actually running a case, which needs
a build. The spec's internal shape was unpinned (found 2026-12-28):
a stdin text past latin-1, a repeat of the wrong shape, a fixture
path escaping the run directory, a non-octal fixture mode, two
variants sharing a name, a non-positive timeout, or a stdin file
pointing at an input that does not exist would each surface only
when that one case finally runs -- or, for a duplicated variant
name, never: the label just collides in the report.

Pinned, 2026-12-28:
- every tracked .json lives in test/io/ or test/unix/, beside a
  same-stem .ml, and parses to an object;
- CASE_FIELDS is spelled identically in run_io.py and run_unix.py,
  and every spec field (top level or inside a variant) is in it;
- variants never mix with top-level fields, is a non-empty list of
  objects, and variant names are non-empty and unique per case;
  name appears only inside variants;
- field shapes: argv/ignore are lists of strings, env maps names
  to strings or null, stdout is pipe|file, timeout a positive
  number, known_fail a non-empty sentence;
- stdin keys stay inside mode/text/utf8/repeat/file, mode is
  pipe|file|null|closed, at most one source, text and repeat text
  encode as latin-1, repeat is [text, positive int], and a file
  source exists under the suite directory without escaping it;
- fixtures are objects with a relative, non-escaping path, keys
  inside path/content/dir/symlink/repeat/mode, at most one kind
  (content, dir, symlink, repeat), dir exactly true, content
  latin-1, repeat as above, and mode an octal string;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/case_spec_surface_audit.py
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SUITES = ("test/io", "test/unix")
STDIN_MODES = {"pipe", "file", "null", "closed"}
STDIN_KEYS = {"mode", "text", "utf8", "repeat", "file"}
FIXTURE_KEYS = {"path", "content", "dir", "symlink", "repeat", "mode"}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def case_fields(rel):
    m = re.search(r"CASE_FIELDS = \{([^}]*)\}", read(rel))
    if not m:
        return None
    return set(re.findall(r'"([^"]+)"', m.group(1)))


io_fields = case_fields("test/run_io.py")
unix_fields = case_fields("test/run_unix.py")
check("CASE_FIELDS spelled in both runners",
      io_fields is not None and unix_fields is not None)
check("CASE_FIELDS identical in run_io.py and run_unix.py",
      io_fields == unix_fields and io_fields is not None,
      "io=%s unix=%s" % (io_fields, unix_fields))
FIELDS = io_fields or set()

tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
specs = [p for p in tracked if p.endswith(".json")]
check("tracked .json specs exist (>=30)", len(specs) >= 30, str(len(specs)))
outside = [p for p in specs
           if os.path.dirname(p) not in SUITES]
check("every tracked .json is an io/unix case spec",
      outside == [], str(outside))
orphans = [p for p in specs
           if p[:-5] + ".ml" not in tracked]
check("every spec sits beside a same-stem .ml",
      orphans == [], str(orphans))


def latin1(s):
    if not isinstance(s, str):
        return False
    try:
        s.encode("latin-1")
        return True
    except UnicodeEncodeError:
        return False


def repeat_ok(v):
    return (isinstance(v, list) and len(v) == 2
            and latin1(v[0])
            and isinstance(v[1], int) and not isinstance(v[1], bool)
            and v[1] > 0)


def rel_inside(p):
    return (isinstance(p, str) and p != ""
            and not p.startswith("/")
            and ".." not in p.split("/"))


problems = []


def note(spec, msg):
    problems.append("%s: %s" % (spec, msg))


def check_stdin(spec, suite, stdin):
    if not isinstance(stdin, dict):
        note(spec, "stdin is not an object")
        return
    extra = set(stdin) - STDIN_KEYS
    if extra:
        note(spec, "stdin keys %s" % sorted(extra))
    if stdin.get("mode", "null") not in STDIN_MODES:
        note(spec, "stdin mode %r" % stdin.get("mode"))
    sources = [k for k in ("text", "utf8", "repeat", "file")
               if k in stdin]
    if len(sources) > 1:
        note(spec, "stdin sources %s" % sources)
    if "text" in stdin and not latin1(stdin["text"]):
        note(spec, "stdin text not latin-1")
    if "utf8" in stdin and not isinstance(stdin["utf8"], str):
        note(spec, "stdin utf8 not a string")
    if "repeat" in stdin and not repeat_ok(stdin["repeat"]):
        note(spec, "stdin repeat shape %r" % (stdin["repeat"],))
    if "file" in stdin:
        if not rel_inside(stdin["file"]):
            note(spec, "stdin file escapes %r" % stdin["file"])
        elif not os.path.exists(os.path.join(ROOT, suite,
                                             stdin["file"])):
            note(spec, "stdin file missing %r" % stdin["file"])


def check_fixtures(spec, fixtures):
    if not isinstance(fixtures, list):
        note(spec, "fixtures is not a list")
        return
    for fx in fixtures:
        if not isinstance(fx, dict):
            note(spec, "fixture is not an object")
            continue
        extra = set(fx) - FIXTURE_KEYS
        if extra:
            note(spec, "fixture keys %s" % sorted(extra))
        if not rel_inside(fx.get("path")):
            note(spec, "fixture path escapes %r" % fx.get("path"))
        kinds = [k for k in ("content", "dir", "symlink", "repeat")
                 if k in fx]
        if len(kinds) > 1:
            note(spec, "fixture kinds %s" % kinds)
        if "dir" in fx and fx["dir"] is not True:
            note(spec, "fixture dir not true")
        if "content" in fx and not latin1(fx["content"]):
            note(spec, "fixture content not latin-1")
        if "symlink" in fx and not isinstance(fx["symlink"], str):
            note(spec, "fixture symlink not a string")
        if "repeat" in fx and not repeat_ok(fx["repeat"]):
            note(spec, "fixture repeat shape %r" % (fx["repeat"],))
        if "mode" in fx:
            try:
                int(fx["mode"], 8)
                if not re.fullmatch(r"0o[0-7]+", fx["mode"]):
                    raise ValueError
            except (ValueError, TypeError):
                note(spec, "fixture mode not octal %r" % fx["mode"])


def check_case(spec, suite, var, in_variant):
    extra = set(var) - FIELDS
    if extra:
        note(spec, "unknown fields %s" % sorted(extra))
    if "name" in var and not in_variant:
        note(spec, "name outside variants")
    for key in ("argv", "ignore"):
        if key in var and not (isinstance(var[key], list) and all(
                isinstance(x, str) for x in var[key])):
            note(spec, "%s not a list of strings" % key)
    if "env" in var:
        env = var["env"]
        if not (isinstance(env, dict) and all(
                isinstance(k, str)
                and (v is None or isinstance(v, str))
                for k, v in env.items())):
            note(spec, "env not a name->string|null map")
    if "stdout" in var and var["stdout"] not in ("pipe", "file"):
        note(spec, "stdout %r" % var["stdout"])
    if "timeout" in var:
        t = var["timeout"]
        if not (isinstance(t, (int, float))
                and not isinstance(t, bool) and t > 0):
            note(spec, "timeout %r" % (t,))
    if "known_fail" in var and not (isinstance(var["known_fail"], str)
                                    and var["known_fail"].strip()):
        note(spec, "known_fail not a sentence")
    if "stdin" in var:
        check_stdin(spec, suite, var["stdin"])
    if "fixtures" in var:
        check_fixtures(spec, var["fixtures"])


variant_cases = 0
for spec in specs:
    suite = os.path.dirname(spec)
    try:
        cfg = json.loads(read(spec))
    except ValueError as e:
        note(spec, "does not parse: %s" % e)
        continue
    if not isinstance(cfg, dict):
        note(spec, "top level is not an object")
        continue
    if "variants" in cfg:
        if set(cfg) != {"variants"}:
            note(spec, "variants mixed with %s"
                 % sorted(set(cfg) - {"variants"}))
        variants = cfg["variants"]
        if not (isinstance(variants, list) and variants
                and all(isinstance(v, dict) for v in variants)):
            note(spec, "variants not a non-empty list of objects")
            continue
        names = [v.get("name") for v in variants]
        if any(not (isinstance(n, str) and n) for n in names):
            note(spec, "variant name missing or empty")
        if len(set(names)) != len(names):
            note(spec, "duplicate variant names %s" % names)
        variant_cases += len(variants)
        for var in variants:
            check_case(spec, suite, var, in_variant=True)
    else:
        check_case(spec, suite, cfg, in_variant=False)

check("every spec shape is sound (%d specs, %d variants)"
      % (len(specs), variant_cases),
      problems == [], "; ".join(problems[:8]))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/case_spec_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/case_spec_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
