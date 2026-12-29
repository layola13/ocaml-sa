#!/usr/bin/env python3
"""Audit: extern u64-count by return-type joint.

Lane count is crossed with return type elsewhere,
and ptr count with return, but not the u64 count
alone. A host marshalling the integer lane wants to
know whether how many u64 parameters an exit takes
predicts what it answers:

- 12 of the 20 joint cells (u64 counts 0..4 by
  returns i32/i64/f64/u64) are occupied. Count
  totals are 67/61/16/4/2, so the surface is a
  0-or-1-u64 surface (128 of 150) with a thin tail.
- f64 returns are sealed to the 0-u64 row: all 20
  sit there, none at 1 or more, the mirror of f64
  parameters travelling alone. u64 returns are
  almost as sealed: the only 2 are sa_thr_tls_get
  at 0 and sa_modstate_get_u64 at 1, so no exit
  with 2 or more u64 parameters answers u64 or f64;
  the tail answers only i32 or i64.
- i64 is modal at counts 0, 1 and 2 (25, 47, 13)
  and ties i32 at 3 (2 each), but the 4-u64 row
  flips entirely: both exits (the aes_gcm pair)
  answer i32. The modal cell overall is 1 u64
  answering i64 with 47, nearly a third of the
  whole surface; next are 0/i64 25 and 0/i32 21.
- The i64 share rises then collapses along the
  count axis: 25/67 at 0, 47/61 at 1, 13/16 at 2,
  2/4 at 3, 0/2 at 4. One or two u64 parameters
  is the value-returning shape; three or more is
  the wide buffer shape (spawn, execve, epoll_ctl,
  aes_gcm) where status answers take over.

This audit pins the joint so an f64 or u64 return
appearing in the u64 tail, or the aes_gcm row
changing answer, is a visible host decision rather
than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 12 of 20 cells
  occupied, count totals 67/61/16/4/2;
- f64 returns all at 0 u64; u64 returns exact pair;
- modal cells 1/i64 47, 0/i64 25, 0/i32 21;
  4-u64 row exact aes_gcm pair answering i32;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/u64_count_return_joint_contract_audit.py
"""

import collections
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

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))


def ptypes(params):
    if not params.strip():
        return []
    return [t.rsplit(":", 1)[-1].strip() for t in params.split(",")]


rows = [(name, ptypes(params).count("u64"), ret)
        for name, params, ret in decls]
joint = collections.Counter((c, r) for _n, c, r in rows)

check("12 of 20 cells occupied",
      len(joint) == 12, str(sorted(joint.items())))
check("u64 count totals 67/61/16/4/2",
      [sum(v for (c, _r), v in joint.items() if c == i)
       for i in range(5)] == [67, 61, 16, 4, 2])
check("full joint table exact",
      dict(joint) == {(0, "i32"): 21, (0, "i64"): 25,
                      (0, "f64"): 20, (0, "u64"): 1,
                      (1, "i32"): 13, (1, "i64"): 47,
                      (1, "u64"): 1, (2, "i32"): 3,
                      (2, "i64"): 13, (3, "i32"): 2,
                      (3, "i64"): 2, (4, "i32"): 2},
      str(sorted(joint.items())))
check("f64 returns sealed to 0 u64, all 20 there",
      [joint.get((c, "f64"), 0) for c in range(5)]
      == [20, 0, 0, 0, 0])
check("u64 returns exact pair at counts 0 and 1",
      sorted((n, c) for n, c, r in rows if r == "u64")
      == [("sa_modstate_get_u64", 1), ("sa_thr_tls_get", 0)])
check("no f64 or u64 return at 2 or more u64 params",
      all(r in ("i32", "i64") for _n, c, r in rows if c >= 2))
check("modal cells 1/i64 47, 0/i64 25, 0/i32 21",
      joint.most_common(3) == [((1, "i64"), 47),
                               ((0, "i64"), 25),
                               ((0, "i32"), 21)],
      str(joint.most_common(3)))
check("i64 modal at counts 0/1/2, tied at 3, absent at 4",
      [joint.get((c, "i64"), 0) for c in range(5)]
      == [25, 47, 13, 2, 0]
      and joint[(3, "i32")] == joint[(3, "i64")] == 2)
check("4-u64 row exact aes_gcm pair answering i32",
      sorted(n for n, c, _r in rows if c == 4)
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"]
      and all(r == "i32" for _n, c, r in rows if c == 4))
check("3-or-more tail exact six wide buffer exits",
      sorted(n for n, c, _r in rows if c >= 3)
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt",
          "sa_pty_spawn_cwd",
          "sa_std_process_spawn_command_ext",
          "sa_term_epoll_ctl", "sa_unix_execve"])

check("README index lists u64-count return joint audit",
      "scripts/u64_count_return_joint_contract_audit.py"
      in readme)
check("ci.yml runs u64-count return joint audit",
      "python3 scripts/u64_count_return_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
