#!/usr/bin/env python3
"""Audit: test/marshal_interop.py's interop shape is the claimed one.

test/marshal_interop.py checks Marshal against stock 4.14.1 in
both directions: both sides write and the files must be
byte-identical, each side reads the other's file and all four
reads agree (physical sharing and cycles included), and the
closure asymmetry is checked rather than assumed -- ours reads
its own closure back and calls it, stock refuses it by name.
No audit referenced it.  Red probe 2026-12-31: weakening the
byte-identity check to a length comparison, deleting the
four-reads-agree check, and deleting the stock-refuses-by-name
check left test_catalog, scripts_catalog, python_source_surface,
gate_coverage and ci_audit_wiring all green -- the harness could
silently stop proving format identity, cross-read agreement or
the closure refusal, and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring claim lines and import surface exactly;
- HERE/WORK/SRC paths exactly, WORK created, prog.ml present;
- run() captures output with timeout=180;
- ours builds via compile.sh, stock via ocamlc, either build
  failure prints the stderr tail and exits 1;
- both sides write, a nonzero write exit is a failure;
- the two written files are compared byte for byte, first
  differing offset and both lengths reported;
- all four reader/writer pairs read, (returncode, stdout)
  recorded, nonzero read exit is a failure, and the four
  results must be one single value;
- the read output is exactly EXPECTED_READ_LINES=29 lines, so
  deleting a value from both the write and read sides of
  prog.ml (red probe 2026-12-31: dropping Compat_32 left a
  self-consistent 28-line stream) cannot shrink the format
  surface silently;
- the closure program exactly: k=40 captured, Marshal.Closures,
  read back and called with 2, unknown argv exits 2;
- closure build, stock build and write steps each check their
  returncode and exit 1 loudly on failure, never judging stale
  clos_* artifacts from an earlier run (red probe 2026-12-31:
  three bare run() calls discarded returncode at lines 74-76
  while this audit stayed 20/20 green);
- our closure round-trips to exactly 42 with exit 0 and stock
  refuses it with "unknown code module" in stderr;
- any failure prints the list and exits 1; the success line
  states byte count, four-read agreement and the closure
  asymmetry;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/marshal_interop_surface_audit.py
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


text = read("test/marshal_interop.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Marshal interop with stock 4.14.1, '
                      'in both directions.'
      and "the two files must be byte-identical" in text
      and "physical sharing and cycles included" in text
      and "stock refuses it by name" in text)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os, subprocess, sys"])
check("HERE, WORK and SRC paths exact, prog.ml present",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK = os.path.join(HERE, "test", "_work", "marshal")'
          in code
      and "os.makedirs(WORK, exist_ok=True)" in code
      and 'SRC = os.path.join(HERE, "test", "marshal", "prog.ml")'
          in code
      and os.path.isfile(os.path.join(ROOT, "test", "marshal",
                                      "prog.ml")))
check("run captures output with timeout 180 exact",
      "def run(cmd, **kw):" in code
      and "return subprocess.run(cmd, capture_output=True, "
          "timeout=180, **kw)" in code)
check("ours builds via compile.sh, failure exits 1 exact",
      'build = run([os.path.join(HERE, "compile.sh"), SRC, "-o", '
      'os.path.join(WORK, "ours")])' in code
      and "if build.returncode != 0:" in code
      and 'print("marshal interop FAILED: build\\n", '
          'build.stderr.decode()[-600:]); sys.exit(1)' in code)
check("stock builds via ocamlc, failure exits 1 exact",
      'stock = run(["ocamlc", "-o", os.path.join(WORK, "stock"), '
      'SRC])' in code
      and "if stock.returncode != 0:" in code
      and 'print("marshal interop FAILED: stock build\\n", '
          'stock.stderr.decode()[-600:]); sys.exit(1)' in code)
check("both sides write, nonzero exit fails exact",
      'for who in ("ours", "stock"):' in code
      and 'r = run([os.path.join(WORK, who), "write", '
          'os.path.join(WORK, who + ".bin")])' in code
      and 'fails.append(f"{who} write: exit {r.returncode} '
          '{r.stderr[-300:]!r}")' in code)
check("written files compared byte for byte exact",
      'ours_bin = open(os.path.join(WORK, "ours.bin"), "rb").read()'
          in code
      and 'stock_bin = open(os.path.join(WORK, "stock.bin"), '
          '"rb").read()' in code
      and "identical = ours_bin == stock_bin" in code
      and "if not identical:" in code)
check("first differing offset and both lengths reported exact",
      "at = next((i for i, (a, b) in enumerate("
      "zip(ours_bin, stock_bin)) if a != b)," in code
      and "min(len(ours_bin), len(stock_bin)))" in code
      and 'fails.append(f"bytes differ at {at} (ours '
          '{len(ours_bin)}, stock {len(stock_bin)})")' in code)
check("all four reader/writer pairs read exact",
      "reads = {}" in code
      and 'for reader in ("ours", "stock"):' in code
      and 'for writer in ("ours", "stock"):' in code
      and 'r = run([os.path.join(WORK, reader), "read", '
          'os.path.join(WORK, writer + ".bin")])' in code
      and "reads[(reader, writer)] = (r.returncode, r.stdout)"
          in code
      and 'fails.append(f"{reader} reading {writer}: exit '
          '{r.returncode} {r.stderr[-300:]!r}")' in code)
check("four reads must agree as one value exact",
      "if len(set(reads.values())) != 1:" in code
      and 'fails.append("the four reads do not agree:\\n" +' in code)
check("read line count pinned at 29 exact",
      "EXPECTED_READ_LINES = 29" in code
      and 'lines = reads[("ours", "stock")][1].decode().count("\\n")'
          in code
      and "if lines != EXPECTED_READ_LINES:" in code
      and 'fails.append(f"read line count {lines} != '
          '{EXPECTED_READ_LINES}")' in code)
check("closure program shape exact",
      'clos = os.path.join(WORK, "closure.ml")' in code
      and "let k = 40 in" in text
      and "Marshal.to_channel oc (fun x -> x + k) "
          "[ Marshal.Closures ];" in text
      and "let f : int -> int = Marshal.from_channel ic in" in text
      and 'Printf.printf "%d\\\\n" (f 2)' in text
      and "| _ -> exit 2" in text)
check("closure built and written by ours, read by both exact",
      '("closure build", [os.path.join(HERE, "compile.sh"), clos,' in code
      and '"-o", os.path.join(WORK, "clos_ours")]),' in code
      and '("closure stock build", ["ocamlc", "-o",' in code
      and 'os.path.join(WORK, "clos_stock"), clos]),' in code
      and '("closure write", [os.path.join(WORK, "clos_ours"), "write",' in code
      and 'os.path.join(WORK, "clos.bin")] )):'.replace(' )',')') in code
      and 'own = run([os.path.join(WORK, "clos_ours"), "read", '
          'os.path.join(WORK, "clos.bin")])' in code
      and 'other = run([os.path.join(WORK, "clos_stock"), "read", '
          'os.path.join(WORK, "clos.bin")])' in code)
check("closure steps fail loudly, no stale artifacts exact",
      "step = run(cmd)" in code
      and "if step.returncode != 0:" in code
      and 'print(f"marshal interop FAILED: {label}\\n",' in code
      and "step.stderr.decode()[-600:])" in code)
check("our closure round-trips to exactly 42 exact",
      'if own.returncode != 0 or own.stdout != b"42\\n":' in code
      and 'fails.append(f"our closure did not come back: '
          '{own.stdout!r} {own.stderr[-200:]!r}")' in code)
check("stock refuses our closure by name exact",
      'if b"unknown code module" not in other.stderr:' in code
      and 'fails.append(f"stock did not refuse our closure by '
          'name: {other.returncode} {other.stderr[-300:]!r}")'
          in code)
check("failure list exits 1 exact",
      "if fails:" in code
      and 'print("marshal interop FAILED:")' in code
      and 'for f in fails: print(" ", f)' in code
      and text.count("sys.exit(1)") == 4)
check("success line states bytes, four reads, closure exact",
      'lines = reads[("ours", "stock")][1].decode().count("\\n")'
          in code
      and 'print(f"marshal interop: {len(ours_bin)} bytes '
          'identical to stock 4.14.1, "' in code
      and 'f"all four reads agree ({lines} checks, sharing and '
          'cycles physical), "' in code
      and 'f"closure round-trips at home and stock refuses it '
          'by name")' in code)
check("README scripts index lists this audit",
      "scripts/marshal_interop_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/marshal_interop_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
