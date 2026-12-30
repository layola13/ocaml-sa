#!/usr/bin/env python3
"""Audit: the flatten scripts' load-bearing lines are the claimed ones.

patches/flatten-ococ192.sh and flatten-ococ194.sh build the pristine
tree the komodo patch applies to in the README quick-start.
patch_surface pins only that the two generations agree with each
other once version/REF/names are normalized, so identical drift in
both stays green.  Red probe 2026-12-31: deleting the
Ocaml_opencode_lib. prefix sed and neutering the HEAD/REF guard
(if [ "$HEAD" = "never" ]) in BOTH scripts left patch_surface
17/17, script_surface 11/11, shell_source_surface 19/19,
release_recipe and version_pin all green.  The same hole covers
the archive/cp tree build, the c_flags.ml drop, the probe-stub
asserts and the ENOSYS ConPTY stubs: drift would surface only
when a reader follows the README and the patch half-applies, or
worse, a bare flatten silently ships as the program.

Pinned, 2026-12-31, per generation where version-specific:
- shebang, flatten claim header and usage line exactly;
- the set-line inventory (set -euo pipefail alone);
- OCOC/OUT argument lines and the REF pin exactly;
- the HEAD guard block exactly, and exit 1 as the only exit;
- the tree-build lines exactly, in order (rm/mkdir, git archive
  of lib+bin at REF, cp lib/*.ml and bin/main.ml, extract cleanup,
  c_flags.ml drop, prefix sed, FLATTEN_OUT export);
- the two python heredoc markers exactly (PY, then PY2);
- the gc_policy stub substitutions and every assert line exactly;
- the 25 stubbed-external names exactly, in order, the five
  ENOSYS-raising ConPTY entries among them, PROBE STUB count 32,
  and both stub-count print lines;
- the tail verification lines exactly (leftover external grep,
  file/line counts, leftover prefix grep, PROBE STUB count);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/flatten_sh_surface_audit.py
"""
import os
import re
import sys

GENS = [
    ("192", "0.1.192", "908b1321",
     "908b132104ea481854c5ec45153db7049947aa4e"),
    ("194", "0.1.194", "054bc18c",
     "054bc18c9debd03d5da9062392bb08bc07ab75b9"),
]
TREE_BUILD = [
    'rm -rf "$OUT" "$OUT.extract"',
    'mkdir -p "$OUT" "$OUT.extract"',
    'git -C "$OCOC" archive "$REF" lib bin | tar -x -C "$OUT.extract"',
    'cp "$OUT.extract"/lib/*.ml "$OUT"/',
    'cp "$OUT.extract"/bin/main.ml "$OUT"/',
    'rm -rf "$OUT.extract"',
    'rm -f "$OUT/c_flags.ml"',
    "sed -i 's/Ocaml_opencode_lib\\.//g' \"$OUT\"/*.ml",
    'export FLATTEN_OUT="$OUT"',
]
ASSERTS = [
    "assert s2 != s and 'PROBE STUB' in s2"
    " and 'external malloc' not in s2",
    "assert n == 1, n",
    "assert n == 1, (fname, name, n)",
]
STUBS = ['mem_total_kb_stub', 'random_bytes', 'fd_is_pipe',
         'fd_kind', 'pipe_available', 'console_available',
         'console_event_kind', 'console_take_focus_in',
         'process_alive', 'real_pid', 'wait_handles',
         'console_get_mode', 'console_set_mode', 'console_get_cp',
         'console_set_cp', 'spawn_conpty_native',
         'write_pipe_native', 'read_pipe_native',
         'pipe_available_native', 'resize_conpty_native',
         'close_conpty_native', 'wait_conpty_native',
         'kill_conpty_native', 'close_handle_conpty_native',
         'console_setup']
ENOSYS = ['spawn_conpty_native', 'write_pipe_native',
          'read_pipe_native', 'resize_conpty_native',
          'wait_conpty_native']
TAIL = [
    "grep -rn '^external' \"$OUT\"/*.ml || true",
    'ls "$OUT"/*.ml | wc -l',
    'wc -l "$OUT"/*.ml | tail -1',
    "grep -rn 'Ocaml_opencode_lib' \"$OUT\"/*.ml | head || true",
    "grep -rn 'PROBE STUB' \"$OUT\"/*.ml | wc -l",
]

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


for gen, ver, short, ref in GENS:
    rel = "patches/flatten-ococ%s.sh" % gen
    text = read(rel)
    lines = text.splitlines()
    code = [l.strip() for l in lines
            if l.strip() and not l.strip().startswith("#")]
    tag = "flatten-%s" % gen

    check("%s shebang, claim header, usage exact" % tag,
          lines[0] == "#!/bin/bash"
          and lines[1] == "# Flatten ococ %s (%s) for ocaml-sa:"
          " lib/*.ml +" % (ver, short)
          and "# usage: flatten-ococ%s.sh OCOC_REPO OUT_DIR" % gen
          in lines,
          repr(lines[:2]))
    check("%s set-line inventory exact" % tag,
          [l for l in code if l.startswith("set ")]
          == ["set -euo pipefail"])
    check("%s argument and REF lines exact" % tag,
          'OCOC=${1:?usage: flatten-ococ%s.sh OCOC_REPO OUT_DIR}'
          % gen in code
          and 'OUT=${2:?usage: flatten-ococ%s.sh OCOC_REPO OUT_DIR}'
          % gen in code
          and "REF=%s" % ref in code)
    check("%s HEAD guard block exact, sole exit 1" % tag,
          ['HEAD=$(git -C "$OCOC" rev-parse HEAD)',
           'if [ "$HEAD" != "$REF" ]; then',
           'echo "ococ HEAD is $HEAD, need $REF (%s);'
           ' checkout it first" >&2' % ver,
           "exit 1", "fi"]
          == [l for l in code
              if "HEAD" in l or l in ("exit 1", "fi")]
          and [l for l in code if l.startswith("exit")]
          == ["exit 1"],
          repr([l for l in code if "HEAD" in l]))
    check("%s tree-build lines exact, in order" % tag,
          [l for l in code if l in TREE_BUILD] == TREE_BUILD,
          repr([l for l in code if l in TREE_BUILD]))
    check("%s heredoc markers exact" % tag,
          [l for l in lines
           if l.startswith("python3 - <<") or l in ("PY", "PY2")]
          == ["python3 - <<'PY'", "PY",
              "python3 - <<'PY2'", "PY2"])
    check("%s assert inventory exact" % tag,
          [l for l in code if l.startswith("assert ")] == ASSERTS,
          repr([l for l in code if l.startswith("assert ")]))
    check("%s stubbed-external names exact (25, in order)" % tag,
          re.findall(r'^\s+"([a-z_0-9]+)":', text, re.M) == STUBS,
          repr(re.findall(r'^\s+"([a-z_0-9]+)":', text, re.M)))
    check("%s ENOSYS raisers exact, PROBE STUB count 32" % tag,
          re.findall(r'"([a-z_0-9]+)": \'let [^\']*ENOSYS',
                     text) == ENOSYS
          and text.count("PROBE STUB") == 32,
          repr(re.findall(r'"([a-z_0-9]+)": \'let [^\']*ENOSYS',
                          text)))
    check("%s stub print lines exact" % tag,
          'print("stubs ok")' in code
          and 'print(f"187 externals stubbed: {total}")' in code)
    check("%s tail verification lines exact" % tag,
          [l for l in lines if l.strip()][-5:] == TAIL,
          repr([l for l in lines if l.strip()][-5:]))

check("README scripts index lists this audit",
      "scripts/flatten_sh_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/flatten_sh_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
