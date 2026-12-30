#!/usr/bin/env python3
"""Audit: test/chunk_identity.py's stale-object contract is claimed.

test/chunk_identity.py is the gate for chunk identity: every
input the identity might miss is a silent stale object, so it
walks body/dead-line edits, dropped references, slot moves,
string consts, SA_* toggles, backend replacement at the same
size and mtime, deleted/tampered stamp neighbours, budgets,
the linker, and the v2/v3/v4 index shapes.  No audit pinned
those assertions (run_tests_surface only lists the file).
Red probe 2026-12-31: deleting the chunk-name, function-order
and stamp-inputs checks (46 to 43 check sites) left the file
compiling with no total gate -- the summary reported derived
passed/failed counts and exited on failures only, so the
identity could stop covering those inputs and nothing would
say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- HERE/WORK paths and EXPECTED_TOTAL 45 with the conditional
  v2 splice check counting itself in conditional_checks;
- all 46 check names in exact order;
- harness anchors (dce.ml copy, ocamlc build, seven runs);
- fixture shape and cold/warm/comment/body/revert flow;
- SA_* toggle, deleted chunk, tampered stamp, budget and
  linker anchors;
- backend copy/replacement inode anchors;
- v3/v2/malformed-digest and v4 partition index anchors;
- identity-versus-pieces anchors (foreign body, preamble,
  stamp, chunk name, function order);
- case-total gate, summary line and exit shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/chunk_identity_surface_audit.py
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


text = read("test/chunk_identity.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Chunk identity from kept digests, '
                      'tested for the ways it can lie.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import importlib.util", "import json", "import os",
          "import shutil", "import subprocess", "import sys",
          "import struct as _struct", "import hashlib"])
check("HERE WORK paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", '
          '"_work_chunk_identity")' in code)
check("EXPECTED_TOTAL 45 and conditional counter exact",
      "EXPECTED_TOTAL = 45" in code
      and "conditional_checks = 0" in code
      and "global conditional_checks" in code
      and "conditional_checks += 1" in code)
check("46 check names in exact order",
      re.findall(r'check\("([^"]+)"', text) == [
          "harness builds",
          "inherited trivia moves the kept digest",
          "resolved slot offset moves the kept digest",
          "dead line moves the digest (conservative, pinned)",
          "rewritten init call moves main's digest, init gone",
          "cold build",
          "cold: nothing cached",
          "partition index: streamed chunks and stamps match kept-.sa",
          "partition index: manifest says partition, records agree",
          "warm: hot cutoff skips frontend and splitter",
          "comment edit: every chunk identity stands, ld skipped",
          "body edit rebuilds its chunk only",
          "revert restores the earlier identity exactly",
          "dead-line edit: output stands, neighbours cached",
          "dropped reference moves the kept set in untouched Lib",
          "restored reference revives it",
          "slot region move rebuilds the referrer",
          "string const edit rebuilds its chunk, neighbours cached",
          "SA_* toggle misses hot cutoff and every chunk",
          "SA_* toggle back misses again",
          "deleted chunk .sa is rewritten, neighbours cached",
          "tampered stamp and deleted object rebuild",
          "budget change repartitions and still runs",
          "budget restored",
          "linker switch relinks without moving chunk identity",
          "linker restored",
          "backend copy: every chunk misses",
          "backend replaced same size+mtime: inode misses",
          "same backend again: hot cutoff hits",
          "keep-sa build",
          "v3 index chunks run",
          "v2 index: text-hash identity, same chunks",
          "v2 identity hits on the second run",
          "malformed kept digest: index refused, text chunks same",
          "frontend streams a version 4 partition index",
          "v2 splice stream: chunks match the kept-.sa chunks",
          "v4 stream: partition chunks match the kept-.sa chunks",
          "malformed partition index: refused, text chunks same",
          "budget-mismatched partition index: text repartitions",
          "identity and pieces agree on sets and line counts",
          "foreign body move: declaring chunk stands, owner moves",
          "digest restored: identity restored",
          "preamble move moves every chunk",
          "stamp inputs move identity",
          "chunk name is in the identity",
          "function order is in the identity"])
check("harness anchors exact",
      'shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),' in code
      and text.count('run "pendingA"') == 1
      and text.count('run "norewrite"') == 1
      and '"ocaml_init_Side_1"' in text)
check("fixture and edit flow anchors exact",
      "let zzz_helper x = x * 3 + 1" in text
      and text.count("122 entry-data side") >= 3
      and "range(200)" in text)
check("SA toggle deleted tampered budget linker anchors",
      '"SA_CHUNK_IDENTITY_PROBE": "1"' in text
      and 'os.remove(os.path.join(units, "Lib.sa"))' in code
      and 'write(os.path.join(units, "Side.stamp"), "bogus\\n")' in code
      and '{"OCAML_SA_UNIT_FUNCS": "1"}' in text
      and '{"OCAML_SA_LD": "ld"}' in text)
check("backend inode anchors exact",
      '"ocaml-sci-81e801c"' in text
      and "os.utime(replacement, ns=(st.st_atime_ns, st.st_mtime_ns))"
      in code
      and "os.rename(replacement, copy)" in code)
check("index shape anchors exact",
      'head[1] = b"2"' in code
      and 'f[11] = b"z" * 32' in code
      and 'index_bytes.startswith(b"ocaml-sa-split-index 4 ")' in text
      and '["--budget-funcs", "1"]' in text)
check("identity versus pieces anchors exact",
      "su.chunk_identity(ch, preamble, funcs, consts, externs,"
      in text
      and "su.chunk_pieces(" in text
      and 'lib_init.digest = b"0" * 32' in code
      and 'renamed = dict(lib_chunk, name="LibRenamed")' in code
      and "funcs=list(reversed(lib_chunk[\"funcs\"]))" in text)
check("case-total gate exact",
      "if passed + len(failed) != EXPECTED_TOTAL + conditional_checks:"
      in code
      and text.count("EXPECTED_TOTAL + conditional_checks") == 3)
check("summary and exit exact",
      'print("chunk_identity: %d passed, %d failed" '
      '% (passed, len(failed)))' in code
      and "return 1 if failed else 0" in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/chunk_identity_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/chunk_identity_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
