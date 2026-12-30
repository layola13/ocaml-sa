#!/usr/bin/env python3
"""Audit: test/gc_gate.py's root discipline is claimed.

test/gc_gate.py is the runtime root-discipline gate over the
SA runtime embedded in bin/main.ml: a runtime function that
allocates twice, allocates in a loop, or runs user code must
carry a shadow frame and restore it; blocking IO must never
show the kernel a heap address while the runtime lock is
dropped; and no value register may be used stale after a
collection point, with every collecting function carrying an
audited VALUES entry.  No audit referenced the file.
Red probe 2026-12-31: weakening the frame rule, the
off-heap pointer rule and the stale-use rule each to False
left scripts_catalog, ci_audit_wiring, gate_coverage,
python_source_surface, gitignore and script_surface all
green -- the gate could stop proving root discipline and
nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- runtime extraction from bin/main.ml and function regex;
- empty-extraction guard: under 100 functions or a missing
  core name (ocaml_alloc/ocaml_gc_collect/ocaml_apply) fails
  loudly instead of passing vacuously (red probe 2026-12-31:
  zero-function runtime exited 0);
- roster counts pinned exactly: 342 runtime functions, 108
  collecting, 20 blocking windows (red probe 2026-12-31: a
  123-function extraction passed rc0 over the missing two
  thirds); VALUES names exactly the collecting roster, orphan
  entries refused, and no duplicate VALUES keys (the table
  carried four duplicated crypto entries whose first copy
  could be gutted silently);
- EXEMPT and USER_CODE sets exactly;
- transitive allocation counting, gc calls skipped;
- frame rule: two allocations, loop allocation, or user
  code without a frame is refused; frame never restored
  is refused; loop back-edge region scan exact;
- blocking window: release/acquire pairing, no ocaml_*
  call with the lock dropped, pointer arguments off-heap
  or constant, bounce scratch never disturbed by an
  allocating or user-code call, unclosed window refused;
- COLLECTS set and may-collect transitive closure exact;
- VALUE_CALLS set exact;
- VALUES table presence: collecting function without an
  entry refused, value-call/frame-load/indirect results
  must be in the entry;
- stale analysis: collection point stales every value
  register, definition freshens, block entry is the union
  of predecessors, iteration to fixpoint;
- failure listing, exit 1, and summary shape exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/gc_gate_surface_audit.py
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


text = read("test/gc_gate.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Runtime root discipline, checked '
                      'mechanically.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import re, sys", "from pathlib import Path"])
check("runtime extraction exact",
      'src = Path(sys.argv[1]).read_text() if len(sys.argv) > 1 '
      'else \\' in code
      and '(Path(__file__).parent.parent / "bin" / "main.ml")'
          '.read_text()' in code
      and 'runtime = src[src.index("let runtime = {|"):'
          'src.index("\\n|}\\n", src.index("let runtime = {|"))]'
          in code)
check("function regex exact",
      'for m in re.finditer(r"^@(\\w+)\\([^)]*\\) -> [^:]+:\\n'
      '(.*?)(?=^@\\w+\\(|^@const |\\Z)",' in code
      and "runtime, re.M | re.S):" in code
      and 'if not l.strip().startswith("//"))' in code)
check("EXEMPT set exact",
      'EXEMPT = {"ocaml_make_bounce", "ocaml_raw_desc", '
      '"ocaml_raw_open",' in code
      and '"ocaml_raw_seek", "ocaml_raw_getcwd", "ocaml_raw_exe",'
          in code
      and '"ocaml_thr_entry",' in code
      and '"ocaml_apply",' in code
      and '"ocaml_run_bounce",' in code
      and '"ocaml_uname_field"}' in code)
check("USER_CODE set exact",
      'USER_CODE = {"ocaml_apply", "ocaml_apply_general", '
      '"ocaml_lazy_force", "call_indirect"}' in code)
check("transitive allocation count exact",
      'if name in ("ocaml_alloc", "ocaml_alloc_st"):' in code
      and "return 1" in code
      and "if name not in funcs or name in seen:" in code
      and 'if c.startswith("ocaml_gc_"):' in code
      and "n += count(c, seen | {name})" in code)
check("frame rule exact",
      "if (n >= 2 or (n >= 1 and loop) or user) and not frame:"
      in code
      and 'frame = "ocaml_gc_shadow_push" in body or '
          '"L_FRAME:" in body' in code
      and 'if name.startswith("ocaml_gc_") or name in '
          '("ocaml_alloc", "ocaml_alloc_st") or name in EXEMPT:'
          in code)
check("loop allocation rule exact",
      'for j in re.findall(r"jmp (L_\\w+)", body):' in code
      and 'if j + ":" in body and body.index(j + ":") < '
          'body.rindex("jmp " + j):' in code
      and 'region = body[body.index(j + ":"):'
          'body.rindex("jmp " + j)]' in code
      and "loop = True" in code)
check("frame restore rule exact",
      'if frame and "ocaml_gc_shadow_restore" not in body and '
      '"store st+40, fr" not in body:' in code
      and 'bad.append(f"{name}: pushes a shadow frame and never '
          'restores it")' in code)
check("blocking window pairing exact",
      'if callee == "ocaml_thr_release":' in code
      and 'bad.append(f"{name}: release inside a released '
          'window")' in code
      and "released = True; io_sites += 1" in code
      and 'bad.append(f"{name}: acquire without a release")'
          in code
      and 'bad.append(f"{name}: released window never '
          're-acquires")' in code)
check("off-heap pointer rule exact",
      'm = re.match(r"(\\w+) = stack_alloc \\d+", line)' in code
      and 'm = re.match(r"(\\w+) = call @ocaml_io_'
          '(scratch|bounce_out)\\(", line)' in code
      and 'm = re.match(r"(\\w+) = add (\\w+), -?\\d+$", line)'
          in code
      and "if v not in offheap and not v.isupper():" in code
      and "io_ptrs += 1" in code)
check("lock-dropped call rule exact",
      'if callee.startswith("ocaml_"):' in code
      and 'bad.append(f"{name}: calls {callee} with the runtime '
          'lock dropped")' in code)
check("bounce scratch rule exact",
      'elif bounced and callee not in ("ocaml_io_bounce_in", '
      '"ocaml_io_scratch_done",' in code
      and '"ocaml_io_scratch", "ocaml_io_bounce_out"):' in code
      and "if count(callee, {name}) or callee in USER_CODE:"
          in code
      and 'if callee in ("ocaml_io_bounce_in", '
          '"ocaml_io_scratch_done"):' in code)
check("COLLECTS and may-collect closure exact",
      'COLLECTS = {"ocaml_alloc_st", "ocaml_gc_collect", '
      '"ocaml_thr_release",' in code
      and '"ocaml_thr_park", "ocaml_thr_tick", '
          '"ocaml_thr_yield_now"}' in code
      and 'may = set(COLLECTS) | {n for n, b in funcs.items() '
          'if "call_indirect" in b}' in code
      and 'if n not in may and any(c in may for c in '
          're.findall(r"call @(\\w+)", b)):' in code
      and "may.add(n); grew = True" in code)
check("VALUE_CALLS set exact",
      'VALUE_CALLS = {"ocaml_alloc", "ocaml_alloc_st", '
      '"ocaml_bytes_alloc",' in code
      and '"ocaml_bytes_alloc_checked",' in code
      and '"ocaml_apply", "ocaml_apply_general", '
          '"ocaml_run_bounce",' in code
      and '"ocaml_lazy_force", "ocaml_lazy_closure",' in code
      and '"ocaml_u_stat_block"}' in code)
check("VALUES entry required exact",
      "for name in sorted(may & set(funcs)):" in code
      and "if name not in VALUES:" in code
      and 'bad.append(f"{name}: can collect and has no VALUES '
          'entry in "' in code)
check("lit VALUES entries exact",
      '"ocaml_lit_string": V("v"), "ocaml_lit_string_h": '
      'V("v"),' in code
      and '"ocaml_lit_float": V("v"),' in code
      and '"ocaml_lit_sized": V("v"),' in code)
check("value result must be in VALUES exact",
      "if dest and callee in VALUE_CALLS and dest not in values:"
      in code
      and 'if dest and re.match(r"load fr[+-]", rest) and dest '
          'not in values:' in code
      and 'if dest and "call_indirect" in rest and dest not in '
          'values:' in code)
check("stale use refused exact",
      "if tok in stale:" in code
      and 'reported.add(f"{name}: {tok} is used stale in "' in code
      and 'for tok in set(re.findall(r"[A-Za-z_]\\w*", rest)) '
          '& values:' in code)
check("stale transfer exact",
      'if callee in may or "call_indirect" in rest:' in code
      and "stale = set(values)" in code
      and "stale.discard(dest)" in code
      and "for _ in range(len(order) + 2):" in code
      and "entry[sname] |= stale; changed = True" in code)
check("block successors exact",
      'm = re.match(r"br \\w+ -> (L_\\w+), (L_\\w+)$", line)'
      in code
      and 'm = re.match(r"jmp (L_\\w+)$", line)' in code
      and "return order[i + 1:i + 2]" in code)
check("empty-extraction guard exact",
      "if len(funcs) < 100 or not {\"ocaml_alloc\", "
      "\"ocaml_gc_collect\"," in code
      and '"ocaml_apply"} <= set(funcs):' in code
      and 'print("gc root gate FAILED: only %d runtime '
          'functions extracted "' in code
      and '"(core present: %s); the gate checked nothing"'
          in code)
check("roster count gate exact",
      "EXPECTED_FUNCTIONS = 342" in code
      and "EXPECTED_COLLECTING = 108" in code
      and "EXPECTED_BLOCKING_WINDOWS = 20" in code
      and "if len(funcs) != EXPECTED_FUNCTIONS:" in code
      and 'print("gc root gate FAILED: %d runtime functions '
          'extracted, "' in code
      and "if io_sites != EXPECTED_BLOCKING_WINDOWS:" in code
      and "if len(may & set(funcs)) != EXPECTED_COLLECTING:" in code)
check("VALUES orphan gate exact",
      "for name in sorted(set(VALUES) - (may & set(funcs))):" in code
      and 'bad.append(f"{name}: VALUES entry in gc_gate.py but '
          'no such "' in code)
values_keys = [part.rsplit('"', 1)[-1]
               for part in text.split('": V(')[:-1]]
check("no duplicate VALUES keys",
      len(values_keys) == 108
      and len(set(values_keys)) == 108
      and all(k.startswith("ocaml_") for k in values_keys),
      "%d literal entries, %d unique"
      % (len(values_keys), len(set(values_keys))))
check("failure and summary shape exact",
      'print("gc root gate FAILED:")' in code
      and "sys.exit(1)" in code
      and 'print(f"gc root gate: {len(funcs)} runtime '
          'functions, frame discipline holds; "' in code
      and 'f"{len(may & set(funcs))} functions can collect, '
          '{stale_sites} collection "' in code
      and 'f"points, no value register used stale")' in code)
check("README scripts index lists this audit",
      "scripts/gc_gate_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/gc_gate_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
