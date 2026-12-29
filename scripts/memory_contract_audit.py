#!/usr/bin/env python3
"""Audit: the memory contract behind the GC heap and every buffer.

Two exits carry all of it, and they are bare syscalls, not sa_*
host services. This audit pins the frontend half so a host
implementing them (sunny's JS host, xiaohuoche's WASM host)
knows the exact shapes:

- two exits, NO capability gate: mmap(addr i64, len u64,
  prot i64, flags i64, fd i64, off i64) -> i64 and
  mprotect(addr i64, len u64, prot i64) -> i64. Neither is
  stripped and no OCAML_SA_EXITS name selects them, so every
  host must supply both imports unconditionally. There is NO
  munmap, madvise or brk exit at all -- pages are only ever
  returned by remapping over them (below), never unmapped;
- mmap is only ever anonymous: fd is always -1, off always 0,
  flags only 16418 (MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE)
  for a fresh reservation at addr 0, or 16434 (the same plus
  MAP_FIXED) to replace a span in place. prot is only 0
  (PROT_NONE reservation) or 3 (read-write); nothing is ever
  mapped executable or read-only. A host may ignore the flag
  bits only if it reproduces their effects: private, zero-
  filled, and NORESERVE -- a prot-0 reservation must not be
  charged as committed memory, because the native shapes
  reserve multi-GiB spans (marshal buffers, the 512MiB
  nursery, the heap cap) and commit from the bottom. The
  WASM profile substitutions shrink the constants, never
  the shapes;
- failure is a negative errno in the register, never -1 in
  general and never a null: ocaml_gc_mmap tests slt p, 0 and
  dies loudly with the errno (OCAML_GC_MMAP). There is no
  Out_of_memory path through mmap -- a host that cannot
  satisfy a reservation kills the program with a named fatal,
  it does not get a retry. mprotect failure is the same
  family (slt r, 0, OCAML_GC_MPROTECT fatal) at every site;
- a MAP_FIXED remap must answer exactly the address asked
  for: all four fixed sites test ne r, addr and die
  (OCAML_GC_RETMAP) otherwise, because a partial replace
  would leave a hole in the heap. The four are: dropping a
  grown IO scratch (prot 0 over the old span), returning a
  >1MiB scratch after a blocking call (prot 3 fresh pages,
  so the next use reads zeroes), the sweep handing whole
  free pages back (prot 3, MADV_DONTNEED spelled with mmap;
  spans under the state+832 threshold, default 64KiB, stay
  resident), and compaction retiring the old heap (prot 0).
  So a host remap must atomically replace the span, zero it
  when prot is 3, and actually release the resident pages --
  a no-op remap keeps every returned page charged forever;
- commit is mprotect from the bottom of a prot-0
  reservation: heap cap reserved whole, committed prefix
  mprotected 3, growth mprotects the next slice (want
  page-rounded, clamped to cap), nursery the same, marshal
  regions double from 64KiB inside their reservation and
  die loudly past it. The only shrink mprotect is
  minor_heap_size going down (prot 0 over the tail, after a
  minor collection); heap shrink never mprotects, it goes
  through the fixed remap above. A host whose mprotect
  cannot raise prot 0 to 3 on a subrange, or lower 3 to 0,
  breaks growth and nursery resize respectively;
- page size is 4096 everywhere, hardcoded: reservations and
  commits round with and -4096, return_span aligns lo up and
  hi down to whole pages. mmap must answer page-aligned
  addresses (the GC bitmap and membership tests assume it)
  and len is always already page-rounded by the caller;
- eager prot-3 reservations are the linear-memory bill a
  bump host pays up front (marker/minor scan stacks,
  remembered set, dirty table, shadow, fin/pend): native
  constants run to 1GiB and the WASM v2 profile cuts them
  by substitution, but a host that charges span for prot-3
  mappings pays the whole reservation at gc_init, before
  any OCaml runs. That accounting, not live data, is what
  the 204.69MiB --version reading was.

Pinned, 2026-12-29:
- the two extern declarations, each exactly once, and no
  munmap/madvise/brk extern anywhere;
- no memory capability in exit_capabilities;
- ocaml_gc_mmap shape: flags 16418, fd -1, negative-errno
  fatal, prot only ever 0 or 3 at its call sites;
- exactly five mmap call sites, four of them MAP_FIXED
  16434 with the exact-address test and RETMAP fatal;
- exactly seven mprotect sites, every failure a named
  fatal, shrink only in set_minor;
- heap/nursery reserve-then-commit-from-bottom shapes and
  the 64KiB return threshold default;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/memory_contract_audit.py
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern mmap(addr: i64, len: u64, prot: i64, "
        "flags: i64, fd: i64, off: i64) -> i64",
        "@extern mprotect(addr: i64, len: u64, prot: i64) -> i64"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

for absent in ("@extern munmap", "@extern madvise", "@extern brk",
               "@extern sbrk"):
    check("no %s exit exists" % absent.split()[1],
          absent not in main_ml)

check("no memory capability gate exists",
      '("memory"' not in main_ml and '("mmap"' not in main_ml
      and '[ (\"signals\", 1); (\"sigmask\", 2); (\"itimer\", 4);'
          ' (\"ioctl\", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


gc_mmap = body_of("ocaml_gc_mmap")
check("gc_mmap: anonymous NORESERVE flags 16418, fd -1, off 0",
      "p = call @mmap(0, len, prot, 16418, -1, 0)" in gc_mmap)
check("gc_mmap: negative errno is a loud fatal, no retry",
      "bad = slt p, 0" in gc_mmap
      and "ocaml_gc_fatal_num(&OCAML_GC_MMAP, 35, e)" in gc_mmap
      and "e = sub 0, p" in gc_mmap)

prots = re.findall(r"call @ocaml_gc_mmap\([^,]+, ([0-9]+)\)", main_ml)
check("gc_mmap call sites: prot only 0 or 3",
      bool(prots) and set(prots) <= {"0", "3"},
      "prots %s" % sorted(set(prots)))

check("exactly five mmap call sites in the runtime",
      main_ml.count("call @mmap(") == 5,
      "count %d" % main_ml.count("call @mmap("))
check("four MAP_FIXED remaps, flags 16434, fd -1",
      main_ml.count(", 16434, -1, 0)") == 4)
check("every fixed remap tests exact address, RETMAP fatal",
      main_ml.count("ocaml_gc_fatal_num(&OCAML_GC_RETMAP, 51,")
      == 4
      and "bad = ne r, old" in body_of("ocaml_io_scratch")
      and "bad = ne r, p" in body_of("ocaml_io_scratch_done")
      and "bad = ne r, lo" in body_of("ocaml_gc_return_span"))

scratch_done = body_of("ocaml_io_scratch_done")
check("scratch return: only past 1MiB, prot-3 fresh pages",
      "big = sgt cap, 1048576" in scratch_done
      and "r = call @mmap(p, cap, 3, 16434, -1, 0)"
          in scratch_done)
ret = body_of("ocaml_gc_return_span")
check("return_span: page-aligns lo up/hi down, threshold "
      "state+832, prot-3 remap",
      "lo = add lo0, 4095" in ret and "lo = and lo, -4096" in ret
      and "hi = and hi0, -4096" in ret
      and "th = load st+832" in ret
      and "r = call @mmap(lo, len, 3, 16434, -1, 0)" in ret)

check("exactly seven mprotect sites, six named fatals "
      "(set_minor shares one)",
      main_ml.count("call @mprotect(") == 7
      and main_ml.count("ocaml_gc_fatal_num(&OCAML_GC_MPROTECT, 46,")
      == 6,
      "sites %d fatals %d" % (
          main_ml.count("call @mprotect("),
          main_ml.count(
              "ocaml_gc_fatal_num(&OCAML_GC_MPROTECT, 46,")))
check("mprotect prot only 0 or 3",
      set(re.findall(r"call @mprotect\([^)]*, ([0-9]+)\)",
                     main_ml)) <= {"0", "3"})

init = body_of("ocaml_gc_init")
check("init: heap cap reserved prot 0, committed prefix "
      "mprotected 3",
      "base = call @ocaml_gc_mmap(cap, 0)" in init
      and "r = call @mprotect(base, committed, 3)" in init)
check("init: nursery 512MiB reserved prot 0, committed "
      "from bottom; return threshold default 64KiB",
      "nur = call @ocaml_gc_mmap(536870912, 0)" in init
      and "r2 = call @mprotect(nur, nurbytes, 3)" in init
      and "retkb = 64" in init and "store st+832, retb" in init)

set_minor = body_of("ocaml_gc_set_minor")
check("set_minor: collect first, grow prot 3, shrink prot 0, "
      "the only shrink mprotect",
      set_minor.index("call @ocaml_gc_minor(st)")
      < set_minor.index("call @mprotect(p, len, 3)")
      and "r = call @mprotect(p, len, 0)" in set_minor
      and main_ml.count("call @mprotect(p, len, 0)") == 1)

ensure = body_of("ocaml_m_ensure")
check("marshal ensure: doubles from 64KiB, loud death past "
      "the reservation",
      "com = 65536" in ensure and "com = shl com, 1" in ensure
      and "ocaml_gc_fatal(&OCAML_M_BIG, 95)" in ensure
      and "p = call @mprotect(base, com, 3)" in ensure)

check("README scripts index lists this audit",
      "- scripts/memory_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/memory_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
