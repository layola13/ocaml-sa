#!/usr/bin/env python3
"""Audit: the memory-block contract (memset, memmove, memcmp).

Three bare libc names carry every bulk byte operation in the
runtime. This audit pins the frontend half so a host
implementing them (sunny's JS host, xiaohuoche's WASM host)
knows the exact shapes:

- all three declared exactly once in the runtime text and
  never stripped (only sigmask/itimer declarations are ever
  removed), none capability-gated, so every host must supply
  all three imports: memmove(&d, &s, n u64) -> i64,
  memset(&d, c i64, n u64) -> i64 and
  memcmp(&a, &b, n u64) -> i64. The return is i64, not a
  pointer, and no memset/memmove caller reads it -- a host
  may answer anything, but the byte effect must be whole;
- memset is called 15 times: twelve with c 0 (shadow frames,
  bitmaps, slots, tables), two with c 90 (0x5a, the GC poison
  fill over the used nursery and over dead major objects --
  the fill is what turns a stale pointer into a loud reading,
  so a host that skips it as dead memory silently removes a
  debugging guarantee), and one with a variable c in
  ocaml_bytes_fill, where c arrives untagged from the OCaml
  char. The host must convert c to a single byte the C way
  (low byte) and fill exactly n bytes: no rounding up to a
  word, because fills land inside heap blocks whose padding
  byte and neighbours are live;
- memmove is called 17 times and must be a true memmove,
  not a memcpy: ocaml_copy_bytes is Bytes.blit, whose source
  and destination may overlap inside one array in either
  direction, and the thread save/restore pair copies the
  40-byte header and 16392-byte shadow area both ways.
  Forward-only copying corrupts an overlapping blit toward
  higher addresses silently. Pointers are unaligned in
  general (string data plus a user offset), n may be 0
  (empty blit), and the copy must touch exactly n bytes --
  literal strings are copied into blocks whose last byte is
  the padding count, written before the copy;
- memcmp is called twice: ocaml_str_eq_const tests the
  result against 0 after a length check, ocaml_str_compare
  reads only the sign over min(la, lb) bytes and then the
  length tail. So the host owes unsigned-byte lexicographic
  order and an honest sign; the magnitude is never read.
  Signed-byte comparison would invert every string with a
  byte over 127 against one under it. n may be 0 (two empty
  strings), which must answer 0 without dereferencing;
- none of the three releases the GIL or may block, allocate
  in the guest, or call back: they run inside GC, inside
  fatal-adjacent paths and under the shadow-frame discipline,
  so a host implementation must be a pure byte operation
  over the guest memory it already holds.

Pinned, 2026-12-29:
- the three extern declarations, each exactly once;
- no capability name for any; only sigmask and itimer
  declarations are ever stripped;
- memset: 15 calls, twelve c 0, two c 90 poison, one
  variable c from untagged char in ocaml_bytes_fill;
- memmove: 17 calls, including ocaml_copy_bytes (Bytes.blit
  overlap) and the 40/16392 thread save/restore pair;
- memcmp: two calls, equality against 0 and sign-only over
  the shorter length, length tail frontend;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/mem_block_contract_audit.py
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

DECLS = [
    "@extern memmove(&d: ptr, &s: ptr, n: u64) -> i64",
    "@extern memset(&d: ptr, c: i64, n: u64) -> i64",
    "@extern memcmp(&a: ptr, &b: ptr, n: u64) -> i64",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for any of the three",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("memset"' not in main_ml
      and '("memmove"' not in main_ml
      and '("memcmp"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern memset' not in main_ml
      and 'sub "@extern memmove' not in main_ml
      and 'sub "@extern memcmp' not in main_ml)

check("memset: 15 calls, twelve zero, two poison 90, one variable",
      main_ml.count("call @memset(") == 15
      and sum(1 for ln in main_ml.splitlines()
              if "call @memset(" in ln and ", 0," in ln) == 12
      and main_ml.count("call @memset(&base, 90, used)") == 1
      and main_ml.count("call @memset(&p, 90, nb)") == 1
      and main_ml.count("call @memset(&d, c, n)") == 1,
      "calls %d" % main_ml.count("call @memset("))
check("bytes_fill c arrives untagged from the OCaml char",
      "[ x; untag f o; untag f n; untag f c ]" in main_ml
      and "@ocaml_bytes_fill(a: i64, off: i64, n: i64, c: i64)"
          in main_ml)

check("memmove: 17 calls including blit and thread pair",
      main_ml.count("call @memmove(") == 17
      and "@ocaml_copy_bytes(dst: i64, doff: i64, src: i64,"
          " soff: i64, n: i64)" in main_ml
      and "r = call @memmove(&d, &s, n)" in main_ml
      and "r = call @memmove(&dst, &b, 40)" in main_ml
      and "r2 = call @memmove(&dst2, &src, 16392)" in main_ml
      and "r = call @memmove(&b, &src, 40)" in main_ml
      and "r2 = call @memmove(&dst, &src2, 16392)" in main_ml,
      "calls %d" % main_ml.count("call @memmove("))

check("memcmp: two calls, equality and sign only",
      main_ml.count("call @memcmp(") == 2
      and "c = call @memcmp(&s, &src, n)\n    z = eq c, 0"
          in main_ml
      and "c = call @memcmp(&a, &b, n)\n    nz = ne c, 0"
          in main_ml
      and "lt = slt c, 0" in main_ml,
      "calls %d" % main_ml.count("call @memcmp("))

check("README scripts index lists this audit",
      "- scripts/mem_block_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/mem_block_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
