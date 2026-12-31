#!/usr/bin/env python3
"""Static audit of the command-line surface (2026-12-28).

Two parsers face the user: the frontend (bin/main.ml parse) and
compile.sh.  They drifted in the usual ways, each silent:

- compile.sh had no --help: --help and any unknown flag were read
  as an input file name, extra arguments were silently ignored,
  a missing -o/--project value died on set -u, and all of it
  happened after a fresh tree had already paid for a dune build.
- The frontend usage line omitted --dce-only and --version, a
  value-taking option with no value reported "unknown option"
  without naming itself, --dce-only with several inputs silently
  eliminated only the first, there was no -- separator, and
  --exits lacked the --exits=... spelling --dce already had.

This audit pins the agreements:

- Every long flag the frontend parser accepts is classified as
  user-facing (named in the usage line) or internal pipeline
  (--unit-cache, --deps, --digests, --cmi-dir, passed by
  compile.sh); a new flag must be classified to land.
- The loud-error arms stay: missing option argument names the
  option, -- ends option parsing, --exits= is accepted,
  --dce-only refuses several inputs, unknown options exit 2.
- compile.sh validates its documented shapes before the
  dune build, and the validation actually behaves: --help exits
  0, unknown/extra/missing-value shapes exit 2 naming the
  problem.  Only shapes that die in validation are run, so the
  audit never builds anything.
- README keeps documenting the compile.sh shapes.

Run: python3 scripts/cli_flag_audit.py   (exit 0 = all green)
"""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


main_ml = read("bin/main.ml")
compile_sh = read("compile.sh")
readme = read("README.md")

failures = []
checks = 0


def check(name, ok, detail=""):
    global checks
    checks += 1
    if ok:
        print("ok   %s" % name)
    else:
        failures.append(name)
        print("FAIL %s %s" % (name, detail))


# ---- frontend flag classification -------------------------------------
parse_start = main_ml.index("let rec parse = function")
parse_end = main_ml.index("\n  parse args;", parse_start)
parse_src = main_ml[parse_start:parse_end]
parse_flags = set()
for m in re.finditer(r'"(--[a-z][a-z0-9-]*)=?"', parse_src):
    parse_flags.add(m.group(1))
parse_flags.discard("--")  # the separator, not a flag

usage_start = main_ml.index('let usage =')
usage_src = main_ml[usage_start:main_ml.index("\n  in", usage_start)]

INTERNAL = {"--unit-cache", "--deps", "--digests", "--cmi-dir"}
USER = parse_flags - INTERNAL
check("frontend: every parse flag classified (user or internal)",
      INTERNAL <= parse_flags,
      "internal flags missing from parser: %s" % (INTERNAL - parse_flags))
for flag in sorted(USER):
    check("frontend: usage names %s" % flag, flag in usage_src)
for flag in sorted(INTERNAL):
    check("frontend: usage omits internal %s" % flag, flag not in usage_src)

check("frontend: missing-argument arm names the option",
      "option %s needs an argument" in parse_src)
check("frontend: -- separator ends option parsing",
      '"--" :: rest -> inputs := !inputs @ rest' in parse_src)
check("frontend: --exits= spelling accepted",
      'String.sub a 0 8 = "--exits="' in parse_src)
check("frontend: unknown option exits 2 loudly",
      "unknown option %s" in parse_src)
check("frontend: --dce-only refuses several inputs",
      "--dce-only takes exactly one .sa file" in main_ml)
check("frontend: no-input error prints the full usage",
      "prerr_endline usage; exit 2" in main_ml)

# ---- compile.sh shape --------------------------------------------------
dune_at = compile_sh.index("dune build -j 2")
parse_at = compile_sh.index('case "${1:-}" in')
check("compile.sh: arguments validated before the dune build",
      parse_at < dune_at)
check("compile.sh: branches consume the parsed MODE/IN/DIR/OUT",
      '[ "$MODE" = project ]' in compile_sh
      and 'IN="$1"; shift' not in compile_sh)

for args, want_rc, want_text in [
    (["--help"], 0, "usage: ./compile.sh"),
    (["-h"], 0, "usage: ./compile.sh"),
    (["--separate", "--help"], 0, "usage: ./compile.sh"),
    (["--chunks-only", "--help"], 0, "--chunks-only cuts"),
    (["--chunks-only", "--bogus"], 2, "unknown option: --bogus"),
    (["--bogus"], 2, "unknown option: --bogus"),
    (["prog.ml", "extra.ml"], 2, "unexpected argument: extra.ml"),
    (["prog.ml", "-o"], 2, "-o needs an output path"),
    (["--project"], 2, "--project needs a directory"),
    (["--project", "/nonexistent-xyz"], 2, "no such directory"),
    (["prog.txt"], 2, "input must be a .ml file"),
    ([], 2, "no input file"),
    (["prog.ml", "-o", "out", "extra"], 2, "unexpected argument: extra"),
    # -o onto the input itself: the link would write the binary
    # over the source and exit 0. Dies in validation, like the
    # shapes above, so the audit still builds nothing.
    (["examples/arrays.ml", "-o", "examples/arrays.ml"], 2,
     "output would overwrite input file"),
]:
    proc = subprocess.run(
        ["./compile.sh"] + args, cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check("compile.sh %s -> rc=%d" % (" ".join(args) or "(none)", want_rc),
          proc.returncode == want_rc and want_text in proc.stdout,
          "rc=%d out=%r" % (proc.returncode, proc.stdout[:200]))

for shape in ["./compile.sh prog.ml -o prog",
              "./compile.sh --project DIR -o prog",
              "./compile.sh --separate --project DIR -o prog",
              "./compile.sh --chunks-only --project DIR -o prog"]:
    check("README documents %s" % shape, shape in readme)

print()
if failures:
    print("%d/%d FAIL: %s" % (len(failures), checks, ", ".join(failures)))
    sys.exit(1)
print("cli_flag_audit: %d/%d PASS" % (checks, checks))
