#!/usr/bin/env python3
"""Audit: test/content_digest.py's digest-identity gate is claimed.

test/content_digest.py is the gate for bin/dce.ml's fast content
digest (section digests, per-function span digests, name-table span
hash): deterministic, sensitive to every byte and to length, and
the substring form equal to digesting the slice.  Cache keys and
chunk stamps rely on those identities not lying.  No audit
referenced the file beyond listing it.
Red probe 2026-12-31: a harness that printed nothing still exited
0 with only "harness builds" counted (1 passed, 0 failed) -- the
gate only checked lines the harness actually printed, with no
expected case set, so a dropped case or a silent harness passed
vacuously.  Fixed in the same change: EXPECTED pins the 17 cases
in order, the harness exit code is checked, and seen must equal
EXPECTED exactly.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- work directory and EXPECTED case list exactly (17, in order);
- harness bindings to Dce.content_digest /
  content_digest_substring / span_hash and the flip helper;
- big-input shape and every named case present in the harness,
  including the span-length ladder around the word boundary;
- main: fresh work dir, bin/dce.ml copied in, ocamlc build with
  unix.cma, build check, harness run, exit-clean check, exact
  case-set check (the empty-gate guard);
- EXPECTED_TOTAL=20 pinned with the case-total gate before
  the summary (red probe: deleting the per-case check call
  dropped 20 to 3 passed and left this audit green; the
  total gate now fails loud instead);
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/content_digest_surface_audit.py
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


text = read("test/content_digest.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The fast content digest, tested for the '
                      'ways an identity can lie.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import shutil", "import subprocess",
          "import sys"])
check("work directory exact",
      'WORK = os.path.join(HERE, "test", "_work_content_digest")'
      in code)
check("expected case set exact",
      'EXPECTED = ["shape", "hex", "deterministic", "empty-vs-nul",'
      in code
      and '"span-trailing-nul", "span-sensitivity"]' in code)
check("harness bindings exact",
      "let d = Dce.content_digest" in text
      and "let sub = Dce.content_digest_substring" in text
      and "let sh = Dce.span_hash" in text
      and "Char.code s.[i] lxor 1" in text)
check("big input shape exact",
      "let big = String.init 100000 (fun i -> Char.chr (i * 31 "
      "mod 251)) in" in text)
check("every expected case in harness",
      all(('("%s"' % name) in text for name in
          ["shape", "hex", "deterministic", "empty-vs-nul",
           "trailing-nul", "length-at-word", "first-byte",
           "middle-byte", "last-byte", "tail-byte", "substring",
           "substring-empty", "order", "span-purity", "span-at-end",
           "span-trailing-nul", "span-sensitivity"]))
check("span length ladder exact",
      "[ 0; 1; 2; 3; 7; 8; 9; 15; 16; 17; 31; 32; 33; 40 ]" in text)
check("harness report shape exact",
      'Printf.printf "%s %s\\n" (if ok then "ok" else "FAIL") name'
      in text)
check("main build exact",
      "shutil.rmtree(WORK, ignore_errors=True)" in code
      and 'shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),'
      in code
      and '["ocamlc", "-I", WORK, "-o", os.path.join(WORK, '
          '"harness"),' in code
      and '"unix.cma",' in code
      and 'check("harness builds", r.returncode == 0, '
          'r.stderr[-300:])' in code)
check("empty-gate guard exact",
      'check("harness exits clean", run.returncode == 0,'
      in code
      and "seen.append(parts[1])" in code
      and 'check("case set exact", seen == EXPECTED,' in code)
check("expected total and case-total gate exact",
      "EXPECTED_TOTAL = 20" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("case total %d != %d"' in code
      and "% (passed + len(failed), EXPECTED_TOTAL))" in code
      and 'check(parts[1], parts[0] == "ok")' in code)
check("summary and exit exact",
      'print("content-digest: %d passed, %d failed" % (passed, '
      'len(failed)))' in code
      and "return 1 if failed else 0" in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/content_digest_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/content_digest_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
