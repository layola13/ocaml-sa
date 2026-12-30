#!/usr/bin/env python3
"""Audit: test/run_tests.sh's differential claim is claimed.

test/run_tests.sh is the main gate: corpus programs compared
byte for byte against stock OCaml 4.14.1 with exit codes,
negative cases refused with exact diagnostics, uncaught
exceptions and multi-file projects compared on stdout,
stderr and exit code, examples matched against stock
including the rundir tree, .sa snapshots byte-identical,
then 32 python harnesses.  Only gate_coverage referenced it,
and only to check test/*.py naming.  Red probe 2026-12-31:
replacing the corpus cmp-plus-exit comparison with true,
emptying one WANT diagnostic and replacing the final
fail gate with true left scripts_catalog, ci_audit_wiring,
gate_coverage, workflow_surface and test_catalog all
green -- the main gate could stop comparing and nothing
would say so.

Pinned, 2026-12-31:
- shebang, stock-referee header claim, set -uo pipefail,
  dune build gate and work dir exact;
- roster counts pinned at runtime before the build
  (corpus 122, neg 22, uncaught 32, projects 9,
  examples 30), live directory counts equal to the pins,
  and the WANT table naming exactly the neg cases, so a
  deleted case, an orphan WANT entry or a neg case with
  no diagnostic (empty grep matches everything) fails
  loudly instead of shrinking the gate (2026-12-31);
- corpus loop: stock referee (unix.cma when Unix appears),
  compile.sh build failure is a FAIL, timeout 10 run,
  cmp stdout plus exit code equality exact;
- negative loop: WANT table 22 entries, accepted is a
  FAIL, diagnostic substring plus file:line shape exact;
- uncaught loop: ocamlc referee, cmp stdout and stderr
  plus exit code exact;
- projects loop: ocamldep order referee, cmp stdout and
  stderr plus exit code, dependency cycle refused with
  ocamldep diagnostic exact;
- examples loop: separate rundirs, same argv, cmp stdout
  plus exit code plus diff -r rundir tree exact, project
  example through --project with cmp exact;
- snapshots: both prog.sa.expected and prog.dce.sa.expected
  cmp byte-identical, UPDATE_SNAPSHOTS deliberate only;
- python harness roster exact and in order (32), each a
  FAIL branch that increments fail and names the harness;
- pass/fail accounting counts and final summary plus
  nonzero-on-any-fail exit exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/run_tests_surface_audit.py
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


text = read("test/run_tests.sh")
lines = text.splitlines()
slines = [l.strip() for l in lines]

check("shebang and referee claim exact",
      lines[0] == "#!/usr/bin/env bash"
      and "# Differential tests: reference is the stock OCaml 4.14.1"
          in text
      and "# compiler's output. Stdout compared byte for byte, "
          "exit codes too." in text)
check("strict mode and build gate exact",
      "set -uo pipefail" in slines
      and 'WORK="$HERE/test/_work"; mkdir -p "$WORK"' in slines
      and '(cd "$HERE" && dune build -j 2) || exit 1' in slines
      and 'pass=0; fail=0; failed=""' in slines)
check("corpus referee exact",
      'for src in "$HERE"/test/corpus/*.ml; do' in slines
      and 'if grep -q "Unix" "$src"; then REF=(ocaml unix.cma); '
          'else REF=(ocaml); fi' in slines)
check("corpus comparison exact",
      'timeout 10 "$WORK/$n" > "$WORK/$n.out" 2>"$WORK/$n.err"; '
          'code=$?' in slines
      and 'if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && '
          '[ "$code" = "$ref_code" ]; then' in text)
check("corpus build failure is fail exact",
      'echo "FAIL $n (build)"' in text
      and text.count('echo "FAIL $n (build)"') == 4)
check("want table size exact",
      len(re.findall(r"\[[a-z0-9_]+\]=", text)) == 22
      and '[n1_cyclic]="not allowed as right-hand side of"' in text
      and '[n22_external_lib]="Unix.map_file' in text)
check("negative refusal exact",
      'for src in "$HERE"/test/neg/*.ml; do' in slines
      and 'echo "FAIL $n (accepted, should refuse)"' in text
      and 'grep -qF "${WANT[$n]}" "$WORK/$n.diag"' in text
      and 'echo "FAIL $n (wrong diagnostic)"' in text)
check("uncaught referee exact",
      'for src in "$HERE"/test/uncaught/*.ml; do' in slines
      and 'ocamlc -w -8 -o "$WORK/$n.refbin"' in text)
check("uncaught comparison exact",
      text.count('cmp -s "$WORK/$n.ref" "$WORK/$n.out" && '
                 'cmp -s "$WORK/$n.ref.err" "$WORK/$n.err" && '
                 '[ "$code" = "$ref_code" ]') == 2)
check("projects referee exact",
      'for proj in "$HERE"/test/projects/*/; do' in slines
      and 'ocamlc -o refbin $(ocamldep -sort "${files[@]}")' in text)
check("cycle refusal exact",
      'elif grep -q "cycle in dependencies" "$WORK/cycle.log"; then'
          in slines
      and 'echo "ok   cycle refused by ocamldep"' in text
      and 'echo "FAIL cycle (accepted)"' in text)
check("examples comparison exact",
      'for src in "$HERE"/examples/*.ml; do' in slines
      and 'diff -r -q "$WORK/$n.refdir" "$WORK/$n.rundir"' in text
      and 'timeout 10 "$WORK/$n" a b' in text)
check("snapshot comparison exact",
      '"snapshot prog.sa.expected snapshot.sa" '
      '"snapshot-dce prog.dce.sa.expected snapshot.dce.sa"' in text
      and 'if cmp -s "$HERE/test/snapshot/$2" "$WORK/$3"; then'
          in slines
      and 'if [ "${UPDATE_SNAPSHOTS:-0}" = 1 ]; then' in slines)
check("cmp and timeout counts exact",
      text.count("cmp -s") == 8 and text.count("timeout 10") == 8)
check("python harness roster exact",
      re.findall(r'python3 "\$HERE/test/([a-z_]+)\.py"', text) == [
          "readable_names", "dce", "dce_modes", "reload_pass",
          "printf_matrix", "scanf_matrix", "cli_harness",
          "stdlib_sweep", "run_io", "gc_gate", "gc_pressure",
          "marshal_interop", "gc_policy", "run_gc", "run_unix",
          "scale", "seplink", "compile_perf", "cmi_repro",
          "dep_order", "unit_cache", "dce_cache", "shape_dce",
          "shape_projection", "chunk_identity", "content_digest",
          "spawn_disabled", "prefix_scope", "bundle_overlap",
          "aes_gcm", "comdat_guard", "fn_size"])
check("accounting counts exact",
      text.count("pass=$((pass+1))") == 43
      and text.count("fail=$((fail+1))") == 49)
check("summary and exit exact",
      lines[-2] == 'echo "$pass passed; $fail failed'
                   '${failed:+; failed:$failed}"'
      and lines[-1] == '[ "$fail" = 0 ]')
check("roster count gate exact",
      "EXPECTED_CORPUS=122; EXPECTED_NEG=22; "
      "EXPECTED_UNCAUGHT=32" in slines
      and "EXPECTED_PROJECTS=9; EXPECTED_EXAMPLES=30" in slines
      and 'echo "FAIL roster $1: $3 cases, expected $2"' in text
      and '[ "$roster_fail" = 0 ] || exit 1' in slines
      and text.index("EXPECTED_CORPUS=122")
          < text.index("(cd \"$HERE\" && dune build -j 2)"))
check("live roster counts equal pins",
      len([f for f in os.listdir(os.path.join(
          ROOT, "test/corpus")) if f.endswith(".ml")]) == 122
      and len([f for f in os.listdir(os.path.join(
          ROOT, "test/neg")) if f.endswith(".ml")]) == 22
      and len([f for f in os.listdir(os.path.join(
          ROOT, "test/uncaught")) if f.endswith(".ml")]) == 32
      and len([d for d in os.listdir(os.path.join(
          ROOT, "test/projects"))
          if os.path.isdir(os.path.join(
              ROOT, "test/projects", d))]) == 9
      and len([f for f in os.listdir(os.path.join(
          ROOT, "examples")) if f.endswith(".ml")]) == 30)
check("want roster matches neg directory exact",
      sorted(re.findall(r"\[([a-z0-9_]+)\]=", text)) == sorted(
          f[:-3] for f in os.listdir(os.path.join(ROOT, "test/neg"))
          if f.endswith(".ml"))
      and 'echo "FAIL roster want-orphan $n' in text
      and 'echo "FAIL roster want-missing $n' in text)
check("line count exact", len(lines) == 583)
check("README scripts index lists this audit",
      "scripts/run_tests_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/run_tests_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
